from sqlalchemy import Engine

from .charges import install_charge_inputs
from .groups import query_charge_groups
from .inputs import Payload
from .reconciliation import reconcile


def compute(payload: Payload, db: Engine) -> dict:
    with db.begin() as connection:
        install_charge_inputs(connection, payload)
        groups = query_charge_groups(connection)
    return reconcile(groups)
