"""Intake forms: what a ticket type asks a requester, and checking their answers.

A form is a list of fields. Each field has a stable `key` (answers are stored under it, so
labels can change freely), a label, optional help text, and a `type` with its own settings.
`validate_answers` is the one place answers are checked: the form builder's preview uses it
now, and ticket creation uses it from Milestone 3.

The ticket's title isn't a form field: every ticket has one, whatever its type.
"""

from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, model_validator

MAX_FIELDS = 50
MAX_OPTIONS = 100

FieldKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Option = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class _FieldBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: FieldKey
    label: Label
    help_text: str = Field(default="", max_length=500)
    required: bool = False


class ShortTextField(_FieldBase):
    type: Literal["short_text"]
    max_length: int = Field(default=200, ge=1, le=1000)


class LongTextField(_FieldBase):
    type: Literal["long_text"]
    max_length: int = Field(default=5000, ge=1, le=20000)


class _ChoiceField(_FieldBase):
    options: list[Option] = Field(min_length=1, max_length=MAX_OPTIONS)

    @model_validator(mode="after")
    def _unique_options(self):
        if len({o.lower() for o in self.options}) != len(self.options):
            raise ValueError(f"{self.label}: options must be unique.")
        return self


class DropdownField(_ChoiceField):
    type: Literal["dropdown"]


class CheckboxesField(_ChoiceField):
    type: Literal["checkboxes"]


class NumberField(_FieldBase):
    type: Literal["number"]
    min: float | None = None
    max: float | None = None
    integer: bool = False

    @model_validator(mode="after")
    def _bounds(self):
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError(f"{self.label}: the minimum is larger than the maximum.")
        return self


class DateField(_FieldBase):
    type: Literal["date"]


class YesNoField(_FieldBase):
    type: Literal["yes_no"]


class FileField(_FieldBase):
    """Files are uploaded with the ticket (Milestone 3, stored in Canada). The answer is
    the list of uploaded file ids; sizes are checked when each file is uploaded."""

    type: Literal["file"]
    max_files: int = Field(default=5, ge=1, le=10)
    max_size_mb: int = Field(default=10, ge=1, le=25)


FormField = Annotated[
    ShortTextField | LongTextField | DropdownField | CheckboxesField | NumberField | DateField
    | YesNoField | FileField,
    Field(discriminator="type"),
]
FIELD_TYPES = ("short_text", "long_text", "dropdown", "checkboxes", "number", "date", "yes_no",
               "file")


class FormDefinition(BaseModel):
    fields: list[FormField] = Field(max_length=MAX_FIELDS)

    @model_validator(mode="after")
    def _unique_keys(self):
        keys = [f.key for f in self.fields]
        if len(set(keys)) != len(keys):
            raise ValueError("Each field needs its own key.")
        return self


_FIELDS = TypeAdapter(list[FormField])


def parse_fields(raw: list[dict]) -> list[FormField]:
    """Stored JSON -> field models (stored forms were validated when saved)."""
    return _FIELDS.validate_python(raw)


def dump_fields(fields: list[FormField]) -> list[dict]:
    return [f.model_dump() for f in fields]


# ---------- answers ----------


def _blank(value: Any) -> bool:
    """Unanswered: nothing, an empty list, or text that's only whitespace."""
    return value is None or value == [] or (isinstance(value, str) and not value.strip())


def _check(field: FormField, value: Any) -> tuple[Any, str | None]:
    """(cleaned value, error message or None) for one answered field."""
    match field:
        case ShortTextField() | LongTextField():
            if not isinstance(value, str):
                return None, "Enter text."
            value = value.strip()
            if len(value) > field.max_length:
                return None, f"Use at most {field.max_length} characters."
            return value, None
        case DropdownField():
            if value not in field.options:
                return None, "Choose one of the options."
            return value, None
        case CheckboxesField():
            if not isinstance(value, list) or not all(v in field.options for v in value):
                return None, "Choose from the options."
            if len(set(value)) != len(value):
                return None, "Each option can be chosen once."
            return [o for o in field.options if o in value], None  # in the form's order
        case NumberField():
            if isinstance(value, bool) or not isinstance(value, int | float):
                return None, "Enter a number."
            if field.integer and value != int(value):
                return None, "Enter a whole number."
            if field.min is not None and value < field.min:
                return None, f"Enter {field.min:g} or more."
            if field.max is not None and value > field.max:
                return None, f"Enter {field.max:g} or less."
            return (int(value) if field.integer else value), None
        case DateField():
            try:
                return date.fromisoformat(value).isoformat(), None
            except (TypeError, ValueError):
                return None, "Enter a date (YYYY-MM-DD)."
        case YesNoField():
            if not isinstance(value, bool):
                return None, "Choose yes or no."
            return value, None
        case FileField():
            if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
                return None, "Attach files."
            if len(value) > field.max_files:
                return None, f"Attach at most {field.max_files} files."
            return value, None
    return None, "Unsupported field."  # pragma: no cover - every type is matched above


def validate_answers(
    fields: list[FormField], answers: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, str]]:
    """(cleaned answers, errors by field key). Valid when errors is empty.

    Unanswered optional fields are left out. A yes/no field marked required must be
    answered (either way); unknown keys are refused rather than silently stored."""
    errors: dict[str, str] = {}
    cleaned: dict[str, Any] = {}
    known = {f.key for f in fields}
    for key in answers.keys() - known:
        errors[key] = "This form has no such field."
    for field in fields:
        value = answers.get(field.key)
        if _blank(value):
            if field.required:
                errors[field.key] = "This field is required."
            continue
        result, error = _check(field, value)
        if error:
            errors[field.key] = error
        else:
            cleaned[field.key] = result
    return cleaned, errors
