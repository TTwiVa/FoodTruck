from datetime import date as BusinessDate
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from pydantic import Field, StringConstraints, field_validator, model_validator

from app.api.ordering import AdminDB, ResourceId
from app.schemas.ordering import Payload, Versioned
from app.services import operations

router = APIRouter(prefix="/api/admin")


class PaymentInput(Versioned):
    method: Literal["CARD", "BANK_TRANSFER"]


class SettingsInput(Payload):
    bank_name: Annotated[str, StringConstraints(min_length=1, max_length=60)] | None = None
    bank_account: Annotated[str, StringConstraints(pattern=r"^[0-9][0-9-]{1,38}[0-9]$")] | None = None
    account_holder: Annotated[str, StringConstraints(min_length=1, max_length=80)] | None = None
    mobile_max_quantity: Annotated[int, Field(strict=True, ge=1, le=10000)] = 20

    @field_validator("bank_name", "bank_account", "account_holder", mode="before")
    @classmethod
    def normalize(cls, value):
        return (value.strip() or None) if isinstance(value, str) else value


class HistoryQuery(Payload):
    date: BusinessDate | None = None
    start_date: BusinessDate | None = None
    end_date: BusinessDate | None = None
    session_id: Annotated[int, Field(ge=1, le=2**63 - 1)] | None = None
    page: Annotated[int, Field(ge=1, le=10**9)] = 1
    page_size: Annotated[int, Field(ge=1, le=100)] = 25

    @model_validator(mode="after")
    def check_range(self):
        if self.date and (self.start_date or self.end_date):
            raise ValueError("Select a date or a range")
        if bool(self.start_date) != bool(self.end_date):
            raise ValueError("Both range endpoints are required")
        if self.start_date and self.end_date < self.start_date:
            raise ValueError("The range ends before it begins")
        return self

    def filename(self):
        date_range = (str(self.date) if self.date else
                      f"{self.start_date}_{self.end_date}" if self.start_date else "all")
        session = f"-session-{self.session_id}" if self.session_id else ""
        return f"foodtruck-{date_range}{session}.csv"


@router.post("/orders/{id}/payment")
def payment(id: ResourceId, body: PaymentInput, db: AdminDB):
    return operations.record_payment(db, id, body)


@router.get("/business/close-review")
def close_review(db: AdminDB):
    return operations.closing_review(db)


@router.get("/settings")
def settings(db: AdminDB):
    return operations.settings(db)


@router.patch("/settings")
def patch_settings(body: SettingsInput, db: AdminDB):
    return operations.update_settings(db, body)


@router.get("/history")
def history(db: AdminDB, query: Annotated[HistoryQuery, Query()]):
    return operations.history(db, query)


@router.get("/history.csv")
def history_csv(db: AdminDB, query: Annotated[HistoryQuery, Query()]):
    file = operations.history_csv(db, query)

    def chunks():
        with file:
            while chunk := file.read(65536):
                yield chunk

    return StreamingResponse(chunks(), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{query.filename()}"'})
