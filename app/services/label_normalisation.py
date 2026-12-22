from app.schemas.food_label import FoodLabelData


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None

    cleaned = " ".join(value.split())

    return cleaned or None


def _clean_list(values: list[str]) -> list[str]:
    cleaned_values = []
    seen = set()

    for value in values:
        cleaned = " ".join(value.split())

        if not cleaned:
            continue

        comparison_key = cleaned.lower()

        if comparison_key in seen:
            continue

        seen.add(comparison_key)
        cleaned_values.append(cleaned)

    return cleaned_values


def normalise_food_label(label: FoodLabelData) -> FoodLabelData:
    return label.model_copy(
        update={
            "product_name": _clean_text(label.product_name),
            "country_code": label.country_code.strip().upper(),
            "label_text": _clean_text(label.label_text),
            "ingredients": _clean_list(label.ingredients),
            "allergens": _clean_list(label.allergens),
            "claims": _clean_list(label.claims),
            "manufacturer_name": _clean_text(label.manufacturer_name),
            "supplier_name": _clean_text(label.supplier_name),
            "source_type": _clean_text(label.source_type),
            "source_filename": _clean_text(label.source_filename),
        }
    )