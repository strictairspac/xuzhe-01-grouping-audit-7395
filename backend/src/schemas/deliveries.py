from pydantic import BaseModel, ConfigDict, Field


class DeliveryOpen(BaseModel):
    model_config = ConfigDict(extra="forbid")
    batch_size: int = Field(default=10, ge=1, le=100)


class Receipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slip_no: str = Field(min_length=1, max_length=64)
    difference_cents: int


class ReceiptBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    receipts: list[Receipt] = Field(min_length=1, max_length=500)
