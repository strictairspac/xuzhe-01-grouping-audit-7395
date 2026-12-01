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
