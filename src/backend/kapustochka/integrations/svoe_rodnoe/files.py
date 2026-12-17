import csv
import json
from datetime import date, datetime, time
from io import BytesIO, StringIO
from typing import Literal
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from .provider import Batch, Dataset, IntegrationError, Order, OrderItem, Product, ProductViews

FileDomain = Literal["products", "orders", "views"]
FileFormat = Literal["csv", "xlsx"]
MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 10_000
MAX_COLUMNS = 64
ORDER_FIELDS = set(Order.model_fields) - {"items"}
LINE_FIELDS = set(OrderItem.model_fields) - {"external_id"}
REQUIRED_COLUMNS = {
    "products": {"external_id", "name"},
    "orders": {"external_id", "created_at", "status", "total", "line_id", "product_id", "quantity"},
    "views": {"product_id", "day", "views"},
}
TEMPLATES = {
    "products": "external_id,name,category,description,price,currency,discounted_price,available,publication_status,stock,created_at,updated_at",
    "orders": "external_id,created_at,updated_at,completed_at,cancelled_at,refunded_at,status,payment_status,total,currency,discount,delivery_cost,refund_amount,line_id,product_id,quantity,unit_price,line_total",
    "views": "product_id,day,views",
}


def invalid(message, *, row=None):
    prefix = f"Строка {row}. " if row is not None else ""
    return IntegrationError("invalid_file", prefix + message)


def workbook_rows(content):
    stream = BytesIO(content)
    with ZipFile(stream) as archive:
        members = archive.infolist()
        if len(members) > 200 or sum(item.file_size for item in members) > 32 * 1024 * 1024:
            raise invalid("Слишком большой лист Excel. Разделите файл на части.")
    stream.seek(0)
    book = load_workbook(stream, read_only=True, keep_links=False, data_only=False)
    try:
        sheet = book.worksheets[0]
        if (sheet.max_column or 0) > MAX_COLUMNS:
            raise invalid("В файле слишком много столбцов.")
        sheet.reset_dimensions()
        for number, row in enumerate(sheet.iter_rows(max_col=MAX_COLUMNS + 1), 1):
            if any(cell.data_type in {"f", "e"} for cell in row):
                raise invalid("Замените формулы и ошибки готовыми значениями.", row=number)
            yield [cell.value for cell in row]
    finally:
        book.close()


def csv_rows(content):
    document = content.decode("utf-8-sig")
    first_line = document.partition("\n")[0]
    delimiters = (",", ";", "\t")
    delimiter = max(delimiters, key=first_line.count)
    yield from csv.reader(StringIO(document, newline=""), delimiter=delimiter, strict=True)


def read_rows(content, format, domain):
    if not content or len(content) > MAX_BYTES:
        raise invalid("Выберите непустой файл размером до 5 МБ.")
    rows = csv_rows(content) if format == "csv" else workbook_rows(content)
    try:
        header = [str(value or "").strip().lower() for value in next(rows, [])]
        while header and not header[-1]:
            header.pop()
        if len(header) > MAX_COLUMNS or len(set(header)) != len(header) or "" in header:
            raise invalid("Проверьте заголовки столбцов. Названия должны быть уникальными.")
        if not REQUIRED_COLUMNS[domain].issubset(header):
            raise invalid(
                "Не хватает обязательных столбцов. Скачайте шаблон для выбранного типа данных."
            )
        for number, row in enumerate(rows, 2):
            if number > MAX_ROWS + 1:
                raise invalid("Лимит файла — 10 000 строк данных. Разделите файл на части.")
            values = [value.strip() if isinstance(value, str) else value for value in row]
            if not any(value is not None and value != "" for value in values):
                continue
            if any(value is not None and value != "" for value in values[len(header) :]):
                raise invalid(
                    "Есть ячейки без заголовков. Проверьте разделители и столбцы.", row=number
                )
            yield (
                number,
                {
                    key: value
                    for key, value in zip(header, values, strict=False)
                    if value is not None and value != ""
                },
            )
    except (
        UnicodeError,
        csv.Error,
        BadZipFile,
        DefusedXmlException,
        InvalidFileException,
        ParseError,
        KeyError,
        TypeError,
        IndexError,
        ValueError,
        OSError,
    ):
        raise invalid(
            "Не удалось прочитать файл. Используйте CSV в UTF-8 или книгу XLSX."
        ) from None
    finally:
        rows.close()


def normalize(values, fields, tz: ZoneInfo):
    output = {}
    for key in fields & values.keys():
        value = values[key]
        if isinstance(value, str) and "\0" in value:
            raise ValueError("invalid character")
        if key.endswith("_at"):
            if isinstance(value, str):
                value = datetime.fromisoformat(value)
            if isinstance(value, date) and not isinstance(value, datetime):
                value = datetime.combine(value, time.min)
            if not isinstance(value, datetime):
                raise ValueError("missing timestamp")
            if value.tzinfo is None:
                value = value.replace(tzinfo=tz)
        elif key in {"attributes", "image_urls", "variants"} and isinstance(value, str):
            value = json.loads(value)
        output[key] = value
    return output


def load_records(content, format, domain, tz):
    products = {}
    orders = {}
    views = {}
    for number, values in read_rows(content, format, domain):
        try:
            if domain == "products":
                product = Product.model_validate(normalize(values, set(Product.model_fields), tz))
                if products.setdefault(product.external_id, product) != product:
                    raise invalid("У одного товара несколько разных строк.", row=number)
                continue
            if domain == "views":
                row = ProductViews.model_validate(
                    normalize(values, set(ProductViews.model_fields), tz)
                )
                if row.day > datetime.now(tz).date():
                    raise invalid("Дата просмотров не может быть в будущем.", row=number)
                if views.setdefault((row.product_id, row.day), row) != row:
                    raise invalid("У товара разные значения просмотров за один день.", row=number)
                continue
            metadata = normalize(values, ORDER_FIELDS, tz)
            order = Order.model_validate(
                metadata
                | {
                    "items": [
                        normalize(values, LINE_FIELDS, tz)
                        | {
                            "external_id": values.get("line_id"),
                        }
                    ]
                }
            )
            item = order.items[0]
            details = order.model_dump(exclude={"items"})
            first_details, items = orders.setdefault(order.external_id, (details, {}))
            if first_details != details:
                raise invalid("Поля заказа должны совпадать во всех его строках.", row=number)
            if items.setdefault(item.external_id, item) != item:
                raise invalid("У позиции заказа несколько разных строк.", row=number)
        except ValidationError as error:
            loc = error.errors(include_input=False)[0]["loc"]
            field = loc[0] if loc else None
            if field == "items" and len(loc) > 2 and loc[2] in LINE_FIELDS | {"external_id"}:
                field = "line_id" if loc[2] == "external_id" else loc[2]
            message = f"Проверьте поле {field}." if field else "Проверьте даты и сумму возврата."
            raise invalid(message, row=number) from None
        except ValueError, OverflowError, RecursionError:
            raise invalid("Проверьте формат дат и дополнительных полей.", row=number) from None
    if not products and not orders and not views:
        raise invalid("В файле нет строк данных.")
    if domain == "products":
        return Batch(list(products.values()))
    if domain == "views":
        return Batch(list(views.values()))
    return Batch(
        [Order(**details, items=list(items.values())) for details, items in orders.values()]
    )


class FileProvider:
    def __init__(self, content: bytes, format: FileFormat, domain: FileDomain, tz: ZoneInfo):
        self.content = content
        self.format = format
        self.domain = domain
        self.tz = tz

    async def get_seller(self):
        return None

    async def get_products(self, cursor):
        if self.domain == "products":
            return await run_in_threadpool(
                load_records, self.content, self.format, self.domain, self.tz
            )

    async def get_orders(self, cursor):
        if self.domain == "orders":
            return await run_in_threadpool(
                load_records, self.content, self.format, self.domain, self.tz
            )

    async def get_customers(self):
        return None

    async def get_promotions(self, cursor):
        return None

    async def load_views(self, _cursors):
        return Dataset(
            views=await run_in_threadpool(
                load_records, self.content, self.format, self.domain, self.tz
            )
        )
