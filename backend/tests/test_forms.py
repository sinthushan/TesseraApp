"""Intake form definitions and the answer checks tickets will use."""

import pytest
from pydantic import ValidationError

from app.teams.forms import FormDefinition, parse_fields, validate_answers

ACCESS_FORM = [
    {"key": "system", "label": "System", "type": "dropdown", "required": True,
     "options": ["VPN", "Email", "Payroll"]},
    {"key": "why", "label": "Why do you need it?", "type": "long_text", "required": True},
    {"key": "start", "label": "Start date", "type": "date"},
    {"key": "groups", "label": "Groups", "type": "checkboxes", "options": ["Read", "Write"]},
    {"key": "seats", "label": "Seats", "type": "number", "min": 1, "max": 50, "integer": True},
    {"key": "urgent", "label": "Urgent?", "type": "yes_no", "required": True},
    {"key": "manager_ok", "label": "Manager approval", "type": "file", "max_files": 2},
    {"key": "ref", "label": "Reference", "type": "short_text", "max_length": 10},
]


@pytest.fixture
def fields():
    return parse_fields(ACCESS_FORM)


def test_complete_answers_are_valid_and_cleaned(fields):
    cleaned, errors = validate_answers(fields, {
        "system": "VPN",
        "why": "  New starter  ",
        "start": "2026-12-30",
        "groups": ["Write", "Read"],
        "seats": 3.0,
        "urgent": False,  # a required yes/no answered "no" is still answered
        "manager_ok": ["file_abc"],
    })

    assert errors == {}
    assert cleaned["why"] == "New starter"
    assert cleaned["groups"] == ["Read", "Write"]  # the form's order
    assert cleaned["seats"] == 3 and isinstance(cleaned["seats"], int)
    assert "ref" not in cleaned  # unanswered optional fields are left out


def test_required_fields(fields):
    _, errors = validate_answers(fields, {"why": "   ", "groups": []})
    assert errors == {"system": "This field is required.", "why": "This field is required.",
                      "urgent": "This field is required."}


@pytest.mark.parametrize(("key", "value", "message"), [
    ("system", "Fax", "Choose one of the options."),
    ("groups", ["Read", "Admin"], "Choose from the options."),
    ("groups", ["Read", "Read"], "Each option can be chosen once."),
    ("seats", 0, "Enter 1 or more."),
    ("seats", 51, "Enter 50 or less."),
    ("seats", 2.5, "Enter a whole number."),
    ("seats", True, "Enter a number."),
    ("seats", "3", "Enter a number."),
    ("start", "30/12/2026", "Enter a date (YYYY-MM-DD)."),
    ("urgent", "yes", "Choose yes or no."),
    ("manager_ok", ["a", "b", "c"], "Attach at most 2 files."),
    ("ref", "x" * 11, "Use at most 10 characters."),
    ("why", 42, "Enter text."),
])
def test_bad_answers(fields, key, value, message):
    base = {"system": "VPN", "why": "x", "urgent": True}
    _, errors = validate_answers(fields, {**base, key: value})
    assert errors == {key: message}


def test_unknown_answers_are_refused(fields):
    _, errors = validate_answers(fields, {"system": "VPN", "why": "x", "urgent": True,
                                          "salary": 1})
    assert errors == {"salary": "This form has no such field."}


@pytest.mark.parametrize(("bad", "fragment"), [
    ([{"key": "a", "label": "A", "type": "short_text"}] * 2, "own key"),
    ([{"key": "Bad Key", "label": "A", "type": "short_text"}], "pattern"),
    ([{"key": "a", "label": "", "type": "short_text"}], "at least 1"),
    ([{"key": "a", "label": "A", "type": "dropdown", "options": []}], "at least 1"),
    ([{"key": "a", "label": "A", "type": "dropdown", "options": ["x", "X"]}], "unique"),
    ([{"key": "a", "label": "A", "type": "number", "min": 5, "max": 1}], "minimum"),
    ([{"key": "a", "label": "A", "type": "signature"}], "does not match any of the expected"),
    ([{"key": "a", "label": "A", "type": "file", "max_files": 50}], "less than or equal"),
    ([{"key": "a", "label": "A", "type": "short_text", "colour": "red"}], "Extra inputs"),
])
def test_bad_form_definitions(bad, fragment):
    with pytest.raises(ValidationError, match=fragment):
        FormDefinition.model_validate({"fields": bad})


def test_form_size_limits():
    too_many = [{"key": f"f{i}", "label": "F", "type": "yes_no"} for i in range(51)]
    with pytest.raises(ValidationError, match="at most 50"):
        FormDefinition.model_validate({"fields": too_many})
