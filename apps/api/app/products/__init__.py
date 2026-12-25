"""Per-product config: which fields to collect and which documents to require."""

from datetime import date
from functools import cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from app.core.clock import today_ist
from app.core.enums import DocumentType, PersonRole, ProductCode

ADULT_AGE = 18
OLDEST_AGE = 120


class FieldError(ValueError):
    """The value breaks a field rule. The message is safe to show to an applicant."""


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FieldDef(_Config):
    key: str
    type: Literal["string", "date", "integer", "enum"]
    critical: bool = False
    min: int | None = None
    max: int | None = None
    options: list[str] | None = None


class RequiredDocument(_Config):
    person: PersonRole
    type: DocumentType


class Product(_Config):
    product_code: ProductCode
    fields: list[FieldDef]
    documents: list[RequiredDocument]

    def field(self, key: str) -> FieldDef:
        for item in self.fields:
            if item.key == key:
                return item
        raise FieldError("Unknown field")


@cache
def load_product(code: ProductCode = ProductCode.EDUCATION) -> Product:
    path = Path(__file__).parent / f"{ProductCode(code).value.lower()}.yaml"
    return Product.model_validate(yaml.safe_load(path.read_text("utf-8")))


def age_on(dob: date, day: date) -> int:
    return day.year - dob.year - ((day.month, day.day) < (dob.month, dob.day))


def _check_range(field: FieldDef, size: int, message: str) -> None:
    if (field.min is not None and size < field.min) or (field.max is not None and size > field.max):
        raise FieldError(message)


def validate_value(
    key: str,
    value: object,
    *,
    today: date | None = None,
    product: ProductCode = ProductCode.EDUCATION,
) -> str | int:
    """Return the clean value, or raise FieldError. Used by the interview and by manual edits."""
    field = load_product(product).field(key)
    if field.type == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            raise FieldError("Enter a whole number")
        _check_range(field, value, "The number is outside the allowed range")
        return value
    if not isinstance(value, str):
        raise FieldError("Enter text")
    text = " ".join(value.split())
    if field.type == "enum":
        if text not in (field.options or []):
            raise FieldError("Choose one of the listed options")
    elif field.type == "date":
        try:
            dob = date.fromisoformat(text)
        except ValueError:
            raise FieldError("Enter a date as YYYY-MM-DD") from None
        if not ADULT_AGE <= age_on(dob, today or today_ist()) <= OLDEST_AGE:
            raise FieldError("The applicant must be 18 or older")
        return dob.isoformat()
    else:
        _check_range(field, len(text), "The text is too short or too long")
    return text
