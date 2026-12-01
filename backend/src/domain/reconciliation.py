from collections import Counter


_LEVELS = {0: "detail", 1: "route", 2: "care", 3: "grand_total"}


def reconcile(groups: list[dict]) -> dict:
    for group in groups:
        group["level"] = _LEVELS[group["grouping_mask"]]
        group["difference_cents"] = group["billed_cents"] - group["expected_cents"]

    detail = [group for group in groups if group["level"] == "detail"]
    status_counts = Counter()
    for group in detail:
        issues = []
        if group["care"] is None:
            issues.append("unclassified")
        if not group["invoices"]:
            issues.append("missing_invoice")
        if not group["packages"]:
            issues.append("missing_package")
        if group["difference_cents"] > 0:
            issues.append("billed_high")
        elif group["difference_cents"] < 0:
            issues.append("billed_low")
        group["issues"] = issues
        group["ready_for_close"] = not issues
        status_counts.update(issues)

    totals = groups[-1]
    can_close = all(group["ready_for_close"] for group in detail)
    return {
        "groups": groups,
        "difference_cents": totals["difference_cents"],
        "issue_counts": dict(status_counts),
        "ready_for_close": can_close,
        "groups_to_review": sum(not group["ready_for_close"] for group in detail),
    }


def difference_entries(groups: list[dict]) -> list[dict]:
    """逐明细组取出需要交财务核签的差异条目：差额非零，或差额为零但带有待补/单边等问题。

    差异单以「线路 + 保全类别」的明细组为一张单，金额取账单减应收的整数分差额。
    线路与类别汇总层不重复出单，避免把同一差额按线路和类别各算一次。
    """
    entries = []
    for group in groups:
        if group["grouping_mask"] != 0:
            continue
        difference = group["billed_cents"] - group["expected_cents"]
        issues = list(group.get("issues") or [])
        if difference == 0 and not issues:
            continue
        entries.append({
            "route": group["route"],
            "care": group["care"],
            "difference_cents": difference,
            "issues": issues,
        })
    entries.sort(key=lambda entry: (entry["route"], entry["care"] or "", entry["difference_cents"]))
    return entries

