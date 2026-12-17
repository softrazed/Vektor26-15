from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Kind = Literal["products", "sales", "promotions", "segments"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1500)]
Money = Annotated[float, Field(ge=0, le=1_000_000_000, allow_inf_nan=False)]
Count = Annotated[int, Field(ge=0, le=1_000_000_000)]
RecordId = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9-]{1,60}$")]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Product(StrictModel):
    name: Name
    description: Note = ""
    stock: Count
    price: Money


class Sale(StrictModel):
    product_id: RecordId
    day: date
    quantity: Annotated[int, Field(ge=1, le=1_000_000_000)]
    revenue: Money


class Promotion(StrictModel):
    name: Name
    product_id: RecordId
    starts: date
    ends: date
    status: Literal["planned", "ready", "completed"]

    @model_validator(mode="after")
    def check_dates(self):
        if self.ends < self.starts:
            raise ValueError("Дата окончания должна быть не раньше начала.")
        return self


class Segment(StrictModel):
    name: Name
    customers: Count
    repeat_customers: Count
    follow_up: Note = ""

    @model_validator(mode="after")
    def check_customers(self):
        if self.repeat_customers > self.customers:
            raise ValueError(
                "Повторных покупателей не может быть больше, чем покупателей в сегменте."
            )
        return self


MODELS = {"products": Product, "sales": Sale, "promotions": Promotion, "segments": Segment}


class Credentials(StrictModel):
    email: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$"
        ),
    ]
    password: Annotated[str, StringConstraints(min_length=10, max_length=128)]


class Registration(Credentials):
    farm_name: Name
    demo: bool = False


class ActionInput(StrictModel):
    expected_day: date
    text: Note = ""
    quantity: Annotated[int, Field(ge=1, le=1_000_000_000)] | None = None
    revenue: Money | None = None


class Feedback(StrictModel):
    text: Note = ""


class ProductPlanning(StrictModel):
    unit_cost: Annotated[Decimal, Field(ge=0, max_digits=16, decimal_places=2)] | None = None
    stock_threshold: Annotated[Decimal, Field(ge=0, max_digits=15, decimal_places=3)] | None = None


class SalesCoverage(StrictModel):
    starts: date
    ends: date


class Question(StrictModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    action_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{24}$")
