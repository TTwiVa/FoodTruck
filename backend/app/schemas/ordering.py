from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

IntId = Annotated[int, Field(strict=True, ge=1, le=2**63 - 1)]
Quantity = Annotated[int, Field(strict=True, ge=0, le=10**9)]
PositiveQuantity = Annotated[int, Field(strict=True, ge=1, le=10**9)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MenuInput(Payload):
    name: Text
    unit_label: Text
    price: Quantity
    active: bool = True
    display_order: Quantity = 0


class Versioned(Payload):
    expected_version: IntId


class MenuPatch(Versioned):
    name: Text | None = None
    unit_label: Text | None = None
    price: Quantity | None = None
    active: bool | None = None
    display_order: Quantity | None = None

    @model_validator(mode="after")
    def check_patch(self):
        values = self.model_dump(exclude_unset=True, exclude={"expected_version"})
        if not values or None in values.values():
            raise ValueError("Provide at least one non-null menu field")
        return self


class Inventory(Versioned):
    delta: Annotated[int, Field(strict=True, ge=-(10**9), le=10**9)] = 0
    manual_sold_out: bool | None = None
    reason: Reason

    @model_validator(mode="after")
    def check_change(self):
        if not self.delta and self.manual_sold_out is None:
            raise ValueError("Provide a delta or manual_sold_out")
        return self


class InitialStock(Payload):
    menu_id: IntId
    quantity: Quantity


class OpenBusiness(Payload):
    inventory: Annotated[list[InitialStock], Field(min_length=1, max_length=512)]


class Mobile(Payload):
    mobile_enabled: bool


class CloseBusiness(Payload):
    confirm_unpaid: bool = False
    confirmed_unpaid_ids: list[IntId] | None = None


class OrderItem(Payload):
    menu_id: IntId
    quantity: PositiveQuantity


class OrderInput(Payload):
    items: Annotated[list[OrderItem], Field(min_length=1, max_length=512)]

    @model_validator(mode="after")
    def unique_items(self):
        if len({item.menu_id for item in self.items}) != len(self.items):
            raise ValueError("Duplicate menu ID")
        return self


class StatusChange(Versioned):
    status: Literal["RECEIVED", "COOKING", "COMPLETED"]


class Cancel(Versioned):
    reason: Reason


class Login(Payload):
    password: Annotated[str, Field(min_length=1, max_length=256)]
