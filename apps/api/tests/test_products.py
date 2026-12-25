import json
from datetime import date
from pathlib import Path

import jsonschema
import pytest

from app.core.enums import ProductCode
from app.products import FieldError, load_product, validate_value

TODAY = date(2026, 12, 26)
CONTRACTS = Path(__file__).parents[3] / "contracts"

SECTION_7_1 = {
    "applicant_name": True,
    "applicant_dob": True,
    "course_name": False,
    "institution_name": False,
    "course_duration_months": False,
    "course_cost_paise": True,
    "requested_amount_paise": True,
    "tenure_months": True,
    "coapplicant_name": True,
    "coapplicant_relation": False,
    "coapplicant_employment": False,
    "coapplicant_income_monthly_paise": True,
    "coapplicant_obligations_monthly_paise": True,
}


def test_section_7_1_education_product_has_exactly_the_13_fields():
    product = load_product(ProductCode.EDUCATION)
    assert {f.key: f.critical for f in product.fields} == SECTION_7_1


def test_section_8_2_required_documents():
    product = load_product(ProductCode.EDUCATION)
    assert {(d.person, d.type) for d in product.documents} == {
        ("APPLICANT", "PAN_CARD"),
        ("COAPPLICANT", "PAN_CARD"),
        ("APPLICANT", "ADMISSION_LETTER"),
        ("APPLICANT", "SELFIE"),
    }


@pytest.mark.parametrize(
    ("key", "good"),
    [
        ("applicant_name", "Asha Rao"),
        ("applicant_dob", "2008-12-26"),
        ("course_duration_months", 72),
        ("course_cost_paise", 1),
        ("requested_amount_paise", 10_000_000),
        ("requested_amount_paise", 200_000_000),
        ("tenure_months", 12),
        ("tenure_months", 120),
        ("coapplicant_relation", "PARENT"),
        ("coapplicant_employment", "RETIRED"),
        ("coapplicant_income_monthly_paise", 0),
    ],
)
def test_section_7_1_boundary_values_are_accepted(key, good):
    assert validate_value(key, good, today=TODAY) == good


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("applicant_name", "A"),
        ("applicant_name", "x" * 101),
        ("applicant_dob", "2008-12-27"),
        ("applicant_dob", "27/12/2000"),
        ("applicant_dob", "1850-01-01"),
        ("course_duration_months", 73),
        ("course_cost_paise", 0),
        ("requested_amount_paise", 9_999_999),
        ("requested_amount_paise", 200_000_001),
        ("requested_amount_paise", 350000.0),
        ("requested_amount_paise", True),
        ("requested_amount_paise", "35000000"),
        ("tenure_months", 11),
        ("tenure_months", 121),
        ("coapplicant_relation", "FRIEND"),
        ("coapplicant_income_monthly_paise", -1),
    ],
)
def test_section_7_1_out_of_range_values_are_rejected(key, bad):
    with pytest.raises(FieldError):
        validate_value(key, bad, today=TODAY)


def test_section_7_1_names_are_trimmed():
    assert validate_value("applicant_name", "  Asha   Rao ", today=TODAY) == "Asha Rao"


def test_section_7_1_unknown_field_is_rejected():
    with pytest.raises(FieldError):
        validate_value("religion", "x", today=TODAY)


def test_contract_fields_schema_matches_product_config():
    schema = json.loads((CONTRACTS / "fields.schema.json").read_text("utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    product = load_product(ProductCode.EDUCATION)
    assert set(schema["properties"]) == {f.key for f in product.fields}
    assert set(schema["required"]) == {f.key for f in product.fields}
    for f in product.fields:
        prop = schema["properties"][f.key]
        assert prop.get("minimum", prop.get("minLength")) == f.min
        assert prop.get("maximum", prop.get("maxLength")) == f.max
        assert prop.get("enum") == f.options
        assert prop["x-critical"] == f.critical
