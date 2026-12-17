import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from typing import Annotated, Literal, Protocol

import httpx
from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    model_validator,
)

ExternalId = Annotated[
    str, StringConstraints(min_length=1, max_length=120, pattern=r"^[^\s\x00-\x1f]+$")
]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
Money = Annotated[Decimal, Field(ge=0, max_digits=16, decimal_places=2, allow_inf_nan=False)]
Quantity = Annotated[Decimal, Field(gt=0, max_digits=15, decimal_places=3, allow_inf_nan=False)]
OrderStatus = Literal["pending", "processing", "completed", "cancelled", "unknown"]
PaymentStatus = Literal["unpaid", "paid", "partially_refunded", "refunded", "unknown"]
Timestamp = Annotated[AwareDatetime, AfterValidator(lambda value: value.astimezone(UTC))]
CustomerMetrics = dict[Literal["unique_customers", "repeat_customers"], int]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, frozen=True)


class Seller(Record):
    external_id: ExternalId | None = None
    farm_name: Label
    region: Label | None = None
    profile: str | None = Field(default=None, max_length=4000)
    delivery_methods: list[Label] = Field(default_factory=list, max_length=20)
    delivery_conditions: str | None = Field(default=None, max_length=1500)
    minimum_order_amount: Money | None = None
    pickup_locations: list[Label] = Field(default_factory=list, max_length=20)
    status: Label | None = None


class Product(Record):
    external_id: ExternalId
    name: Label
    category: Label | None = None
    description: str | None = Field(default=None, max_length=4000)
    attributes: dict[Label, Label] = Field(default_factory=dict, max_length=50)
    image_urls: list[HttpUrl] = Field(default_factory=list, max_length=20)
    price: Money | None = None
    currency: Literal["RUB"] = "RUB"
    discounted_price: Money | None = None
    available: bool | None = None
    publication_status: Literal["published", "draft", "archived", "unknown"] | None = None
    stock: Annotated[Decimal, Field(ge=0, max_digits=15, decimal_places=3)] | None = None
    production_volume: Quantity | None = None
    expires_on: date | None = None
    variants: list[Label] = Field(default_factory=list, max_length=30)
    created_at: Timestamp | None = None
    updated_at: Timestamp | None = None


class OrderItem(Record):
    external_id: ExternalId
    product_id: ExternalId
    quantity: Quantity
    unit_price: Money | None = None
    line_total: Money | None = None


class Order(Record):
    external_id: ExternalId
    status: OrderStatus
    payment_status: PaymentStatus = "unknown"
    created_at: Timestamp
    updated_at: Timestamp | None = None
    completed_at: Timestamp | None = None
    cancelled_at: Timestamp | None = None
    refunded_at: Timestamp | None = None
    total: Money
    currency: Literal["RUB"] = "RUB"
    discount: Money | None = None
    delivery_cost: Money | None = None
    refund_amount: Money | None = None
    items: list[OrderItem] = Field(min_length=1, max_length=10_000)

    @model_validator(mode="after")
    def validate_order(self):
        if self.refund_amount is not None and self.refund_amount > self.total:
            raise ValueError("refund exceeds order total")
        if any(
            stamp is not None and stamp < self.created_at
            for stamp in (
                self.updated_at,
                self.completed_at,
                self.cancelled_at,
                self.refunded_at,
            )
        ):
            raise ValueError("event time precedes order creation")
        if len({item.external_id for item in self.items}) != len(self.items):
            raise ValueError("duplicate order line ID")
        return self


class Promotion(Record):
    external_id: ExternalId
    name: Label
    code: Label | None = None
    discount_amount: Money | None = None
    discount_percent: Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)] | None = None
    starts_at: Timestamp | None = None
    ends_at: Timestamp | None = None
    active: bool | None = None
    product_ids: list[ExternalId] = Field(default_factory=list)


class ProductViews(Record):
    product_id: ExternalId
    day: date
    views: Annotated[int, Field(ge=0, le=1_000_000_000)]


@dataclass(frozen=True)
class Batch[T]:
    records: list[T]
    checkpoint: str | None = None


@dataclass(frozen=True)
class Dataset:
    seller: Seller | None = None
    products: Batch[Product] | None = None
    orders: Batch[Order] | None = None
    promotions: Batch[Promotion] | None = None
    customer_metrics: CustomerMetrics | None = None
    views: Batch[ProductViews] | None = None


class Provider(Protocol):
    async def get_seller(self) -> Seller | None: ...
    async def get_products(self, cursor: str | None) -> Batch[Product] | None: ...
    async def get_orders(self, cursor: str | None) -> Batch[Order] | None: ...
    async def get_customers(self) -> CustomerMetrics | None: ...
    async def get_promotions(self, cursor: str | None) -> Batch[Promotion] | None: ...


async def sync_all(provider: Provider, cursors: dict[str, str]) -> Dataset:
    return Dataset(
        seller=await provider.get_seller(),
        products=await provider.get_products(cursors.get("products")),
        orders=await provider.get_orders(cursors.get("orders")),
        promotions=await provider.get_promotions(cursors.get("promotions")),
        customer_metrics=await provider.get_customers(),
    )


class IntegrationError(Exception):
    def __init__(self, code: str, message: str, *, retry_after: float | None = None):
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after


def retry_after_seconds(value: str) -> float | None:
    if re.fullmatch(r"[0-9]{1,10}", value):
        return float(value)
    try:
        return max(0, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
    except ValueError, TypeError, OverflowError:
        return None


@dataclass(frozen=True)
class Page[T]:
    records: list[T] = field(default_factory=list)
    next_cursor: str | None = None
    checkpoint: str | None = None


class ReadClient:
    """HTTP transport for a future authorized adapter. The caller supplies its contract and auth."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        base_url: str,
        auth: httpx.Auth | None = None,
        *,
        timeout: float = 15,
        attempts: int = 3,
        max_retry_delay: float = 30,
    ):
        base = httpx.URL(base_url)
        if base.scheme != "https" or not base.host or base.userinfo or base.query or base.fragment:
            raise ValueError("An HTTPS API base URL without credentials is required.")
        if timeout <= 0 or attempts < 1 or max_retry_delay < 0:
            raise ValueError("Invalid transport retry or timeout settings.")
        self.client = client
        self.base_url = str(base).rstrip("/")
        self.auth = auth
        self.timeout = timeout
        self.attempts = attempts
        self.max_retry_delay = max_retry_delay

    async def get_json(self, path: str, params: dict | None = None):
        if not re.fullmatch(r"/[A-Za-z0-9_/-]+", path) or path.startswith("//"):
            raise ValueError("Use a relative API route.")
        for attempt in range(self.attempts):
            retry_after = None
            try:
                response = await self.client.get(
                    self.base_url + path,
                    params=params,
                    auth=self.auth,
                    timeout=self.timeout,
                    follow_redirects=False,
                )
            except httpx.RequestError:
                error = IntegrationError("transport_error", "Не удалось связаться с площадкой.")
            else:
                status = response.status_code
                if status in {401, 403}:
                    raise IntegrationError(
                        "authorization_required", "Проверьте разрешение на чтение данных."
                    )
                if status == 429:
                    retry_after = retry_after_seconds(response.headers.get("Retry-After", ""))
                    error = IntegrationError(
                        "rate_limited",
                        "Площадка ограничила частоту запросов.",
                        retry_after=retry_after,
                    )
                elif status in {408, 425, 500, 502, 503, 504}:
                    retry_after = retry_after_seconds(response.headers.get("Retry-After", ""))
                    error = IntegrationError(
                        "upstream_unavailable",
                        "Площадка временно недоступна.",
                        retry_after=retry_after,
                    )
                elif not response.is_success:
                    raise IntegrationError("upstream_rejected", "Площадка отклонила запрос.")
                else:
                    try:
                        return response.json()
                    except ValueError:
                        raise IntegrationError(
                            "invalid_response", "Площадка вернула неверный формат."
                        ) from None
            delay = max(min(2**attempt, self.max_retry_delay), retry_after or 0)
            if attempt + 1 == self.attempts or delay > self.max_retry_delay:
                raise error from None
            await asyncio.sleep(delay)

    async def paginate[T](
        self,
        route: str,
        params_for: Callable[[str | None], dict],
        parse: Callable[[object], Page[T]],
        *,
        max_pages: int = 1000,
    ) -> Batch[T]:
        records: list[T] = []
        seen: set[str] = set()
        cursor = checkpoint = None
        for _ in range(max_pages):
            try:
                page = parse(await self.get_json(route, params_for(cursor)))
            except ValueError, KeyError, TypeError:
                raise IntegrationError(
                    "invalid_response", "Площадка вернула неверный формат."
                ) from None
            records.extend(page.records)
            checkpoint = page.checkpoint if page.checkpoint is not None else checkpoint
            cursor = page.next_cursor
            if cursor is None:
                return Batch(records, checkpoint)
            if cursor in seen:
                break
            seen.add(cursor)
        raise IntegrationError("incomplete_pagination", "Не удалось получить все страницы.")
