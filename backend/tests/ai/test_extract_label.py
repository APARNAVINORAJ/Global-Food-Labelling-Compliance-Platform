"""Tests for app.services.ai.extract_label. Vision is a fake."""
from dataclasses import dataclass

from app.services.ai.bedrock import Completion
from app.services.ai.extract_label import (
    UNREADABLE,
    ExtractionError,
    extract_label,
    parse_fields,
)
from app.services.ai.label_check import FIELD_KEYS


@dataclass
class FakeVision:
    """Returns canned text for any image, and records the prompt it was given."""

    reply_text: str
    prompt: str | None = None
    max_tokens: int | None = None

    def read_image(self, image_bytes: bytes, media_type: str, prompt: str,
                    max_tokens: int = 600) -> Completion:
        self.prompt = prompt
        self.max_tokens = max_tokens
        return Completion(
            text=self.reply_text,
            input_tokens=900,
            output_tokens=80,
            model="fake-vision-model",
        )


FULL_REPLY = """product_name: Choc Chip Muesli Bars
business_name_address: Sunrise Bakery Pty Ltd, 12 Miller Street, Auckland
ingredient_list: Rolled oats, wheat flour, sugar, vegetable oil, honey, salt
allergen_declaration: Contains wheat, soy
nutrition_information: Energy 1850kJ, Protein 6.2g, Fat 14.1g
country_of_origin: Made in New Zealand
storage_instructions: Store in a cool, dry place
net_weight_volume: 180g
date_marking: Best Before 12 03 2027
lot_identification: LOT 24A118"""


def extract(reply: str):
    return extract_label(b"fake-image-bytes", "image/jpeg", FakeVision(reply))


def test_all_ten_fields_parsed():
    result = extract(FULL_REPLY)
    assert list(result.fields.keys()) == FIELD_KEYS
    assert result.fields["product_name"] == "Choc Chip Muesli Bars"
    assert result.fields["net_weight_volume"] == "180g"
    assert result.fields["lot_identification"] == "LOT 24A118"
    assert all(v for v in result.fields.values())


def test_model_and_token_counts_returned():
    result = extract(FULL_REPLY)
    assert result.model == "fake-vision-model"
    assert result.input_tokens == 900
    assert result.output_tokens == 80


def test_omitted_field_comes_back_empty_rather_than_missing():
    reply = "product_name: Rolled Oats\nnet_weight_volume: 750g"
    result = extract(reply)
    assert set(result.fields) == set(FIELD_KEYS)
    assert result.fields["date_marking"] == ""
    assert result.fields["lot_identification"] == ""
    assert result.fields["product_name"] == "Rolled Oats"


def test_field_present_but_blank_stays_empty():
    reply = "product_name: Rolled Oats\ndate_marking:\nnet_weight_volume: 750g"
    result = extract(reply)
    assert result.fields["date_marking"] == ""


def test_unknown_keys_are_ignored():
    reply = (
        "product_name: Rolled Oats\n"
        "barcode: 9310072010015\n"
        "confidence: high\n"
        "verdict: compliant\n"
        "net_weight_volume: 750g"
    )
    result = extract(reply)
    assert set(result.fields) == set(FIELD_KEYS)
    assert "barcode" not in result.fields
    assert "verdict" not in result.fields


def test_values_containing_colons_survive_parsing():
    reply = (
        "product_name: Rolled Oats\n"
        "allergen_declaration: Contains: wheat, soy\n"
        "storage_instructions: Refrigerate below 4:00 degrees; ratio 1:2\n"
        "net_weight_volume: 750g"
    )
    result = extract(reply)
    assert result.fields["allergen_declaration"] == "Contains: wheat, soy"
    assert result.fields["storage_instructions"] == "Refrigerate below 4:00 degrees; ratio 1:2"


def test_multi_line_field_joined_with_semicolons_loses_nothing():
    reply = (
        "product_name: Rolled Oats\n"
        "nutrition_information: Servings per pack: 33; Serving size: 30g; "
        "Energy: 700kJ; Protein: 2.1g; Fat, total: 1.4g; Carbohydrate: 16.5g; "
        "Sugars: 1.2g; Sodium: 45mg\n"
        "net_weight_volume: 750g"
    )
    result = extract(reply)
    value = result.fields["nutrition_information"]
    for part in ("Servings per pack", "Serving size", "Energy", "Protein",
                 "Fat, total", "Carbohydrate", "Sugars", "Sodium"):
        assert part in value
    assert value == (
        "Servings per pack: 33; Serving size: 30g; Energy: 700kJ; "
        "Protein: 2.1g; Fat, total: 1.4g; Carbohydrate: 16.5g; Sugars: 1.2g; "
        "Sodium: 45mg"
    )


def test_two_column_panel_keeps_both_columns():
    reply = (
        "product_name: Rolled Oats\n"
        "nutrition_information: Energy: Per serving 700kJ, Per 100g 2330kJ; "
        "Protein: Per serving 2.1g, Per 100g 7.0g; "
        "Sodium: Per serving 45mg, Per 100g 150mg\n"
        "net_weight_volume: 750g"
    )
    result = extract(reply)
    value = result.fields["nutrition_information"]
    assert "Per serving 700kJ" in value and "Per 100g 2330kJ" in value
    assert "Per serving 2.1g" in value and "Per 100g 7.0g" in value
    assert "Per serving 45mg" in value and "Per 100g 150mg" in value


def test_value_containing_a_colon_still_parses():
    reply = (
        "product_name: Rolled Oats\n"
        "nutrition_information: Servings per pack: 33; Serving size: 30g\n"
        "net_weight_volume: 750g"
    )
    result = extract(reply)
    assert result.fields["nutrition_information"] == "Servings per pack: 33; Serving size: 30g"
    assert result.fields["net_weight_volume"] == "750g"


def test_empty_response_raises():
    for reply in ("", "   \n  \n"):
        try:
            extract(reply)
        except ExtractionError:
            continue
        raise AssertionError(f"expected ExtractionError for reply {reply!r}")


def test_unreadable_image_raises():
    try:
        extract(UNREADABLE)
    except ExtractionError:
        return
    raise AssertionError("expected ExtractionError for an unreadable image")


def test_response_with_no_recognised_fields_raises():
    try:
        extract("I am sorry, I cannot make out any text in this photograph.")
    except ExtractionError:
        return
    raise AssertionError("expected ExtractionError when no field was read")


def test_all_fields_blank_raises():
    reply = "\n".join(f"{key}:" for key in FIELD_KEYS)
    try:
        extract(reply)
    except ExtractionError:
        return
    raise AssertionError("expected ExtractionError when every field came back blank")


def test_parse_is_case_insensitive_on_keys_and_tolerates_blank_lines():
    fields = parse_fields("\nProduct_Name: Rolled Oats\n\nNET_WEIGHT_VOLUME: 750g\n")
    assert fields["product_name"] == "Rolled Oats"
    assert fields["net_weight_volume"] == "750g"


def test_prompt_forbids_judging_and_guessing():
    vision = FakeVision(FULL_REPLY)
    extract_label(b"fake-image-bytes", "image/png", vision)
    prompt = (vision.prompt or "").lower()
    assert "do not judge compliance" in prompt
    assert "never guess" in prompt
    for key in FIELD_KEYS:
        assert key in prompt


def test_default_max_tokens_is_passed_through():
    vision = FakeVision(FULL_REPLY)
    extract_label(b"fake-image-bytes", "image/jpeg", vision)
    assert vision.max_tokens == 600


def test_custom_max_tokens_is_passed_through():
    vision = FakeVision(FULL_REPLY)
    extract_label(b"fake-image-bytes", "image/jpeg", vision, max_tokens=250)
    assert vision.max_tokens == 250


def test_result_reports_elapsed_seconds():
    result = extract(FULL_REPLY)
    assert isinstance(result.elapsed_seconds, float)
    assert result.elapsed_seconds >= 0
