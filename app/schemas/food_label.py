from typing import Optional

from pydantic import BaseModel, Field


class NutritionInformation(BaseModel):
    energy_kj: Optional[float] = None
    protein_g: Optional[float] = None
    fat_total_g: Optional[float] = None
    saturated_fat_g: Optional[float] = None
    carbohydrate_g: Optional[float] = None
    sugars_g: Optional[float] = None
    sodium_mg: Optional[float] = None


class FoodLabelData(BaseModel):
    product_name: Optional[str] = None
    country_code: str = Field(default="AU", min_length=2, max_length=2)

    label_text: Optional[str] = None

    ingredients: list[str] = Field(default_factory=list)
    allergens: list[str] = Field(default_factory=list)
    claims: list[str] = Field(default_factory=list)

    nutrition: Optional[NutritionInformation] = None

    manufacturer_name: Optional[str] = None
    supplier_name: Optional[str] = None

    source_type: Optional[str] = None
    source_filename: Optional[str] = None


class FoodLabelResponse(BaseModel):
    status: str
    message: str
    data: FoodLabelData