SAMPLE = {
    "packages": [
        {
            "package_id": "BOX-GLASS-13",
            "route": "EAST",
            "care": "humidity",
            "crates": 2,
            "base_cents_per_crate": 1300,
            "controlled_minutes": 31,
        },
        {
            "package_id": "BOX-INK-27",
            "route": "EAST",
            "care": "humidity",
            "crates": 1,
            "base_cents_per_crate": 600,
            "controlled_minutes": 30,
        },
        {
            "package_id": "BOX-COIN-04",
            "route": "EAST",
            "care": None,
            "crates": 1,
            "base_cents_per_crate": 900,
            "controlled_minutes": 0,
        },
        {
            "package_id": "BOX-BRONZE-11",
            "route": "WEST",
            "care": "shock",
            "crates": 1,
            "base_cents_per_crate": 1500,
            "controlled_minutes": 60,
        },
    ],
    "invoice_lines": [
        {"line_id": "INV-041", "route": "EAST", "care": "humidity", "billed_cents": 4600},
        {"line_id": "INV-042", "route": "EAST", "care": None, "billed_cents": 900},
        {"line_id": "INV-043", "route": "SOUTH", "care": "dry", "billed_cents": 700},
    ],
}
