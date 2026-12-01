from sqlalchemy import (
    JSON, BigInteger, Boolean, Column, ForeignKey, Index, Integer, MetaData, String, Table, Text,
    UniqueConstraint,
)


metadata = MetaData()
users = Table(
    "users", metadata,
    Column("email", String(160), primary_key=True),
    Column("role", String(16), nullable=False),
    Column("password_hash", String(256), nullable=False),
)
inputs = Table(
    "input_batches", metadata,
    Column("id", String(36), primary_key=True),
    Column("label", String(100), nullable=False),
    Column("owner", String(160), ForeignKey("users.email"), nullable=False),
    Column("checksum", String(64), nullable=False),
    Column("payload", JSON, nullable=False),
    Column("is_demo", Boolean, nullable=False),
    Column("created_at_ms", BigInteger, nullable=False),
)
runs = Table(
    "runs", metadata,
    Column("id", String(36), primary_key=True),
    Column("input_id", String(36), ForeignKey("input_batches.id"), nullable=False),
    Column("actor", String(160), ForeignKey("users.email"), nullable=False),
    Column("status", String(16), nullable=False),
    Column("created_at_ms", BigInteger, nullable=False),
    Column("finished_at_ms", BigInteger),
    Column("attempts", Integer, nullable=False),
    Column("claim", String(36)),
    Column("lease_at_ms", BigInteger),
    Column("error", Text),
    Index("runs_claim_order", "status", "created_at_ms"),
)
results = Table(
    "run_evidence", metadata,
    Column("run_id", String(36), ForeignKey("runs.id"), primary_key=True),
    Column("checksum", String(64), nullable=False),
    Column("evidence", JSON, nullable=False),
)
audits = Table(
    "audit_events", metadata,
    Column("id", String(36), primary_key=True),
    Column("actor", String(160), ForeignKey("users.email"), nullable=False),
    Column("action", String(24), nullable=False),
    Column("subject", String(36), nullable=False),
    Column("created_at_ms", BigInteger, nullable=False),
    Index("audit_created", "created_at_ms"),
)

# 差异单：一次核销执行成功后，按有差额的明细组逐张出单。出单时间以执行完成时间为准，
# 与批次受理（入队）的先后无关。开账时被冻结进某一账（delivery_id），此后随该账交账。
difference_slips = Table(
    "difference_slips", metadata,
    Column("id", String(36), primary_key=True),
    Column("run_id", String(36), ForeignKey("runs.id"), nullable=False),
    Column("slip_no", String(64), nullable=False, unique=True),
    Column("route", String(40), nullable=False),
    Column("care", String(16)),
    Column("difference_cents", BigInteger, nullable=False),
    Column("issues", JSON, nullable=False),
    Column("issued_at_ms", BigInteger, nullable=False),
    Column("delivery_id", String(36)),
    Column("ordinal", Integer),
    Column("batch_seq", Integer),
    Column("acknowledged_at_ms", BigInteger),
    Index("difference_slips_pool", "delivery_id", "issued_at_ms", "slip_no"),
    Index("difference_slips_batch", "delivery_id", "batch_seq"),
    Index("difference_slips_number", "delivery_id", "slip_no"),
)
# 交账：开账那一刻冻结的差异单集合。分批取单，凭回执推进。
deliveries = Table(
    "deliveries", metadata,
    Column("id", String(36), primary_key=True),
    Column("actor", String(160), ForeignKey("users.email"), nullable=False),
    Column("status", String(16), nullable=False),
    Column("batch_size", Integer, nullable=False),
    Column("slip_count", Integer, nullable=False),
    Column("delivered", Integer, nullable=False),
    Column("acknowledged", Integer, nullable=False),
    Column("opened_at_ms", BigInteger, nullable=False),
    Column("completed_at_ms", BigInteger),
    # 仅未交账的交账记录持有一个固定值，已交账置空；唯一约束保证同一时刻只有一账未结。
    Column("open_slot", String(4)),
    UniqueConstraint("open_slot", name="deliveries_single_open"),
    Index("deliveries_status", "status", "opened_at_ms"),
)
