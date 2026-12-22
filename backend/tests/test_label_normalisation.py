from app.schemas.food_label import FoodLabelData
from app.services.label_normalisation import normalise_food_label


def test_food_label_normalisation():
    label = FoodLabelData(
        product_name="   Test   Product   ",
        country_code="au",
        ingredients=[
            " Sugar ",
            "sugar",
            "Milk",
            "",
        ],
        allergens=[
            " Wheat ",
            "wheat",
        ],
        claims=[
            " Made in Australia ",
            "made in australia",
        ],
        manufacturer_name="   Example Foods   ",
    )

    result = normalise_food_label(label)

    assert result.product_name == "Test Product"
    assert result.country_code == "AU"

    assert result.ingredients == [
        "Sugar",
        "Milk",
    ]

    assert result.allergens == [
        "Wheat",
    ]

    assert result.claims == [
        "Made in Australia",
    ]

    assert result.manufacturer_name == "Example Foods"