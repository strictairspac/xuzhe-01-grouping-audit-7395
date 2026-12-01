"""差异交付单：开账、分批取单、凭回执推进与交账完成。

核心不变量：

* 开账时冻结单据集合；成员以「出单时间」为准，与批次受理先后无关。取单期间照常核销，
  后来出单的留在池中，留给下一次开账。
* 同一时刻只有一账未结（``open_slot`` 唯一约束）；并发开账沿用它，共用同一份进度。
* 并发取单串行化在同一行锁上；没有回执就重发原批，取单中断恢复后亦然。
* 回执逐张核对「单号 + 差额」；重试旧回执幂等不重复签收；未派发（后来出的）单据
  不能凭回执签掉。
"""

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from src.constants import Action, DeliveryStatus, Status
from src.database import engine
from src.domain.reconciliation import difference_entries
from src.encoding import new_id, now_ms
from src.models import deliveries, difference_slips, results, runs
from src.repositories.audit import record


class NoOutstandingSlips(Exception):
    """池中没有可交账的差异单。"""


class DeliveryAlreadyOpen(Exception):
    """另一个开账抢先提交，需回读已存在的未结账。"""


# 开账串行锁键：并发开账只有一个赢家。
_OPEN_LOCK = 0x0DE11
_SLIP_NUMBER_FORMAT = "DS-{run_id}-{index:02d}"
_OPEN_SLOT = "open"


def _slip_number(run_id: str, index: int) -> str:
    return _SLIP_NUMBER_FORMAT.format(run_id=run_id, index=index)


def record_difference_slips(connection, run_id: str, issued_at_ms: int, evidence: dict) -> int:
    """在一次执行完成的事务内为有差额的明细逐张出单；同一执行重复调用不会重复出单。"""
    already = connection.execute(
        select(func.count()).select_from(difference_slips).where(difference_slips.c.run_id == run_id)
    ).scalar_one()
    if already:
        return 0
    entries = difference_entries(evidence.get("groups") or [])
    for index, entry in enumerate(entries, start=1):
        connection.execute(difference_slips.insert().values(
            id=new_id(),
            run_id=run_id,
            slip_no=_slip_number(run_id, index),
            route=entry["route"],
            care=entry["care"],
            difference_cents=entry["difference_cents"],
            issues=entry["issues"],
            issued_at_ms=issued_at_ms,
        ))
    return len(entries)


def backfill_difference_slips(connection) -> None:
    """为历史成功执行补出差异单（功能上线前已完成的核销），出单时间取执行完成时间。"""
    issued = set(connection.execute(select(difference_slips.c.run_id).distinct()).scalars())
    rows = connection.execute(
        select(runs.c.id, runs.c.finished_at_ms, results.c.evidence)
        .select_from(runs.join(results, runs.c.id == results.c.run_id))
        .where(runs.c.status == Status.SUCCEEDED)
        .order_by(runs.c.finished_at_ms, runs.c.id)
    ).mappings().all()
    for row in rows:
        if row["id"] in issued:
            continue
        record_difference_slips(connection, row["id"], row["finished_at_ms"] or now_ms(), row["evidence"])


def _public_slip(slip) -> dict:
    return {
        "slip_no": slip["slip_no"],
        "route": slip["route"],
        "care": slip["care"],
        "difference_cents": slip["difference_cents"],
        "issues": slip["issues"],
        "batch_seq": slip["batch_seq"],
        "acknowledged": slip["acknowledged_at_ms"] is not None,
    }


def _counts(connection, delivery_id: str):
    delivered = connection.execute(
        select(func.count()).select_from(difference_slips)
        .where(difference_slips.c.delivery_id == delivery_id, difference_slips.c.batch_seq.is_not(None))
    ).scalar_one()
    acknowledged = connection.execute(
        select(func.count()).select_from(difference_slips)
        .where(difference_slips.c.delivery_id == delivery_id, difference_slips.c.acknowledged_at_ms.is_not(None))
    ).scalar_one()
    return delivered, acknowledged


def _summary(connection, delivery, reused: bool = False) -> dict:
    delivered, acknowledged = _counts(connection, delivery["id"])
    return {
        "id": delivery["id"],
        "status": delivery["status"],
        "batch_size": delivery["batch_size"],
        "slip_count": delivery["slip_count"],
        "delivered": delivered,
        "acknowledged": acknowledged,
        "opened_at_ms": delivery["opened_at_ms"],
        "completed_at_ms": delivery["completed_at_ms"],
        "completed": delivery["status"] == DeliveryStatus.COMPLETED,
        "reused": reused,
    }


def _settle(connection, delivery) -> None:
    """刷新计数；签收齐备时置为交账完成，并释放「未结账」席位。"""
    delivered, acknowledged = _counts(connection, delivery["id"])
    if delivery["status"] == DeliveryStatus.COMPLETED or acknowledged < delivery["slip_count"]:
        connection.execute(deliveries.update().where(deliveries.c.id == delivery["id"]).values(
            delivered=delivered, acknowledged=acknowledged,
        ))
        return
    connection.execute(deliveries.update().where(deliveries.c.id == delivery["id"]).values(
        status=DeliveryStatus.COMPLETED, delivered=delivered, acknowledged=acknowledged,
        completed_at_ms=now_ms(), open_slot=None,
    ))
    record(connection, delivery["actor"], Action.DELIVERY_CLOSED, delivery["id"])


def open_delivery(actor: str, batch_size: int) -> dict:
    """开账：冻结此刻已出单且尚未签收的差异单。已有未结账时沿用它，共用进度。"""
    with engine.begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _OPEN_LOCK})

        existing = connection.execute(
            select(deliveries).where(deliveries.c.status == DeliveryStatus.OPEN)
        ).mappings().first()
        if existing is not None:
            return _summary(connection, existing, reused=True)

        backfill_difference_slips(connection)
        frozen = connection.execute(
            select(difference_slips)
            .where(difference_slips.c.delivery_id.is_(None))
            .order_by(difference_slips.c.issued_at_ms, difference_slips.c.slip_no)
            .with_for_update()
        ).mappings().all()
        if not frozen:
            raise NoOutstandingSlips

        row = {
            "id": new_id(), "actor": actor, "status": DeliveryStatus.OPEN,
            "batch_size": batch_size, "slip_count": len(frozen),
            "delivered": 0, "acknowledged": 0, "opened_at_ms": now_ms(), "open_slot": _OPEN_SLOT,
        }
        try:
            with connection.begin_nested():
                connection.execute(deliveries.insert().values(**row))
        except IntegrityError as error:
            # 仅当撞的是「未结账唯一席位」时才视为并发开账；其余完整性错误照常抛出。
            if "single_open" not in str(error).lower():
                raise
            raise DeliveryAlreadyOpen from error

        for ordinal, slip in enumerate(frozen):
            connection.execute(difference_slips.update().where(difference_slips.c.id == slip["id"]).values(
                delivery_id=row["id"], ordinal=ordinal,
            ))
        record(connection, actor, Action.DELIVERY_OPEN, row["id"])
        stored = connection.execute(
            select(deliveries).where(deliveries.c.id == row["id"])
        ).mappings().first()
        return _summary(connection, stored)


def get_delivery(delivery_id: str, include_slips: bool = False):
    with engine.connect() as connection:
        row = connection.execute(
            select(deliveries).where(deliveries.c.id == delivery_id)
        ).mappings().first()
        if row is None:
            return None
        summary = _summary(connection, row)
        if include_slips:
            slips = connection.execute(
                select(difference_slips).where(difference_slips.c.delivery_id == delivery_id)
                .order_by(difference_slips.c.ordinal)
            ).mappings().all()
            summary["slips"] = [_public_slip(slip) for slip in slips]
        return summary


def list_deliveries(limit: int, offset: int):
    with engine.connect() as connection:
        rows = connection.execute(
            select(deliveries).order_by(deliveries.c.opened_at_ms.desc(), deliveries.c.id.desc())
            .limit(limit).offset(offset)
        ).mappings().all()
        return [_summary(connection, row) for row in rows]


def _batch_reply(connection, delivery, slips, batch_seq, resend: bool) -> dict:
    delivered, acknowledged = _counts(connection, delivery["id"])
    return {
        "delivery_id": delivery["id"],
        "status": delivery["status"],
        "batch_seq": batch_seq,
        "resend": resend,
        "slip_count": delivery["slip_count"],
        "delivered": delivered,
        "acknowledged": acknowledged,
        "slips": [_public_slip(slip) for slip in slips],
        "completed": False,
    }


def _completed_reply(connection, delivery) -> dict:
    delivered, acknowledged = _counts(connection, delivery["id"])
    return {
        "delivery_id": delivery["id"],
        "status": delivery["status"],
        "batch_seq": None,
        "resend": False,
        "slip_count": delivery["slip_count"],
        "delivered": delivered,
        "acknowledged": acknowledged,
        "slips": [],
        "completed": delivery["status"] == DeliveryStatus.COMPLETED,
    }


def pull_batch(delivery_id: str, actor: str):
    """取下一批。上一批尚未签齐时重发原批；签齐后派发新批，全部签完即交账完成。"""
    with engine.begin() as connection:
        delivery = connection.execute(
            select(deliveries).where(deliveries.c.id == delivery_id).with_for_update()
        ).mappings().first()
        if delivery is None:
            return None
        if delivery["status"] == DeliveryStatus.COMPLETED:
            return _completed_reply(connection, delivery)

        slips = connection.execute(
            select(difference_slips).where(difference_slips.c.delivery_id == delivery_id)
            .order_by(difference_slips.c.ordinal)
        ).mappings().all()

        last_seq = max((slip["batch_seq"] for slip in slips if slip["batch_seq"] is not None), default=None)
        outstanding = [slip for slip in slips if slip["batch_seq"] == last_seq] if last_seq is not None else []
        if outstanding and any(slip["acknowledged_at_ms"] is None for slip in outstanding):
            # 回执未齐：重发原批，不推进进度——并发取单、中断恢复都走这里。
            return _batch_reply(connection, delivery, outstanding, last_seq, resend=True)

        pending = [slip for slip in slips if slip["batch_seq"] is None][:delivery["batch_size"]]
        if not pending:
            _settle(connection, delivery)
            refreshed = connection.execute(
                select(deliveries).where(deliveries.c.id == delivery_id)
            ).mappings().first()
            return _completed_reply(connection, refreshed)

        next_seq = 0 if last_seq is None else last_seq + 1
        for slip in pending:
            connection.execute(difference_slips.update().where(difference_slips.c.id == slip["id"]).values(
                batch_seq=next_seq,
            ))
        dispatched_total = sum(1 for slip in slips if slip["batch_seq"] is not None) + len(pending)
        connection.execute(deliveries.update().where(deliveries.c.id == delivery_id).values(
            delivered=dispatched_total,
        ))
        record(connection, actor, Action.DELIVERY_BATCH, delivery_id)
        return _batch_reply(connection, delivery, [{**slip, "batch_seq": next_seq} for slip in pending], next_seq, resend=False)


def receive(delivery_id: str, receipts: list[dict], actor: str):
    """逐张核对单号与差额后签收；幂等、不越批、不签未派发的单。"""
    with engine.begin() as connection:
        delivery = connection.execute(
            select(deliveries).where(deliveries.c.id == delivery_id).with_for_update()
        ).mappings().first()
        if delivery is None:
            return None

        slips = connection.execute(
            select(difference_slips).where(difference_slips.c.delivery_id == delivery_id)
        ).mappings().all()
        by_number = {slip["slip_no"]: dict(slip) for slip in slips}

        accepted: list[str] = []
        duplicate: list[str] = []
        rejected: list[dict] = []
        for receipt in receipts:
            slip = by_number.get(receipt["slip_no"])
            if slip is None:
                rejected.append({"slip_no": receipt["slip_no"], "reason": "unknown_slip"})
            elif slip["difference_cents"] != receipt["difference_cents"]:
                rejected.append({"slip_no": receipt["slip_no"], "reason": "difference_mismatch"})
            elif slip["acknowledged_at_ms"] is not None:
                duplicate.append(receipt["slip_no"])
            elif slip["batch_seq"] is None:
                rejected.append({"slip_no": receipt["slip_no"], "reason": "not_dispatched"})
            else:
                stamp = now_ms()
                connection.execute(difference_slips.update().where(difference_slips.c.id == slip["id"]).values(
                    acknowledged_at_ms=stamp,
                ))
                slip["acknowledged_at_ms"] = stamp  # 同一请求里的重复回执按幂等处理
                accepted.append(receipt["slip_no"])

        completed = _settle(connection, delivery)
        record(connection, actor, Action.DELIVERY_RECEIPT, delivery_id)
        refreshed = connection.execute(
            select(deliveries).where(deliveries.c.id == delivery_id)
        ).mappings().first()
        delivered, acknowledged = _counts(connection, delivery_id)
        return {
            "delivery_id": delivery_id,
            "status": refreshed["status"],
            "slip_count": refreshed["slip_count"],
            "delivered": delivered,
            "acknowledged": acknowledged,
            "accepted": accepted,
            "duplicate": duplicate,
            "rejected": rejected,
            "completed": refreshed["status"] == DeliveryStatus.COMPLETED,
        }
