from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


Code = Annotated[str, Field(min_length=1, max_length=40, pattern=r"^[A-Z0-9][A-Z0-9_-]*$")]
Care = Literal["dry", "humidity", "shock"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Package(Record):
    package_id: Code
    route: Code
    care: Care | None
    crates: int = Field(ge=1, le=20)
    base_cents_per_crate: int = Field(ge=0, le=100_000)
    controlled_minutes: int = Field(ge=0, le=1440)


class CarrierLine(Record):
    line_id: Code
    route: Code
    care: Care | None
    billed_cents: int = Field(ge=0, le=20_000_000)


class Payload(Record):
    packages: list[Package] = Field(min_length=0, max_length=500)
    invoice_lines: list[CarrierLine] = Field(min_length=0, max_length=500)

    @model_validator(mode="after")
    def require_manifest_or_invoice(self) -> "Payload":
        if not (self.packages or self.invoice_lines):
            raise ValueError("至少提交一条护箱记录或账单")
        for records, key in ((self.packages, "package_id"), (self.invoice_lines, "line_id")):
            if len({getattr(record, key) for record in records}) != len(records):
                raise ValueError(f"{key} 必须唯一")
        return self
