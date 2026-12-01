from sqlalchemy import Connection, text


_CHARGE_GROUPS = text("""
    WITH charges AS (
        SELECT p.route, p.care, p.crates AS crate_count, 1 AS package_count,
               0 AS invoice_count,
               p.crates * (p.base_cents_per_crate
                 + ((p.controlled_minutes + 29) / 30) * coalesce(r.cents_per_period, 0))
                 AS expected_cents,
               0::bigint AS billed_cents
        FROM audit_packages p
        LEFT JOIN audit_care_rates r USING (care)
        UNION ALL
        SELECT route, care, 0, 0, 1, 0, billed_cents FROM audit_invoice_lines
    )
    SELECT GROUPING(route, care) AS grouping_mask, route, care,
           sum(crate_count)::bigint AS crates, sum(package_count)::bigint AS packages,
           sum(invoice_count)::bigint AS invoices,
           sum(expected_cents)::bigint AS expected_cents,
           sum(billed_cents)::bigint AS billed_cents
    FROM charges
    GROUP BY GROUPING SETS ((route, care), (route), (care), ())
    ORDER BY grouping_mask, route COLLATE "C" NULLS LAST, care COLLATE "C" NULLS LAST
""")


def query_charge_groups(connection: Connection) -> list[dict]:
    return [dict(row) for row in connection.execute(_CHARGE_GROUPS).mappings()]
