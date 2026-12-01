from sqlalchemy import Connection, text

from .inputs import Payload


CARE_RATES = {"dry": 0, "humidity": 250, "shock": 400}


def install_charge_inputs(connection: Connection, payload: Payload) -> None:
    connection.execute(text("""
        CREATE TEMP TABLE audit_packages (
            package_id text PRIMARY KEY, route text NOT NULL, care text,
            crates integer NOT NULL, base_cents_per_crate integer NOT NULL,
            controlled_minutes integer NOT NULL
        ) ON COMMIT DROP
    """))
    connection.execute(text("""
        CREATE TEMP TABLE audit_invoice_lines (
            line_id text PRIMARY KEY, route text NOT NULL, care text, billed_cents bigint NOT NULL
        ) ON COMMIT DROP
    """))
    connection.execute(text("""
        CREATE TEMP TABLE audit_care_rates (
            care text PRIMARY KEY, cents_per_period integer NOT NULL
        ) ON COMMIT DROP
    """))
    connection.execute(
        text("INSERT INTO audit_care_rates VALUES (:care, :cents)"),
        [{"care": care, "cents": cents} for care, cents in CARE_RATES.items()],
    )
    if payload.packages:
        connection.execute(text("""
            INSERT INTO audit_packages VALUES
            (:package_id, :route, :care, :crates, :base_cents_per_crate, :controlled_minutes)
        """), [package.model_dump() for package in payload.packages])
    if payload.invoice_lines:
        connection.execute(text("""
            INSERT INTO audit_invoice_lines VALUES (:line_id, :route, :care, :billed_cents)
        """), [line.model_dump() for line in payload.invoice_lines])
