import re

from app.schemas.integration import (
    AnswerResult,
    Citation,
    ClaimsCheckRequest,
    ComplianceCheck,
    ComplianceResult,
    ExtractLabelResponse,
    IngredientsCheckRequest,
    LabelCheckRequest,
)


LABEL_FIELDS = (
    ("Product name", "product_name"),
    ("Business name and address", "business_name_address"),
    ("Ingredient list", "ingredient_list"),
    ("Allergen declaration", "allergen_declaration"),
    ("Nutrition information", "nutrition_information"),
    ("Country of origin", "country_of_origin"),
    ("Storage instructions", "storage_instructions"),
    ("Net weight or volume", "net_weight_volume"),
    ("Date marking", "date_marking"),
    ("Lot identification", "lot_identification"),
)


def _citation(jurisdiction: str) -> Citation:
    return Citation(
        jurisdiction=jurisdiction,
        standard="Standard 1.2.1",
        clause="1.2.1-6",
        section_title="Information requirements",
        page_start=10,
        page_end=11,
        document_version="March 2025 compilation",
        relevance_score=0.9,
    )


class IntegrationFixtureService:
    """Contract fixtures used until the AI-owned services replace this layer."""

    def check_label(self, request: LabelCheckRequest) -> ComplianceResult:
        checks: list[ComplianceCheck] = []
        for item, field_name in LABEL_FIELDS:
            value = getattr(request, field_name).strip()
            if not value:
                checks.append(
                    ComplianceCheck(
                        item=item,
                        status="NON_COMPLIANT",
                        reason="NOT_PROVIDED",
                        message=f"{item} was not provided.",
                        recommendation=f"Add the required {item.lower()}.",
                    )
                )
            elif field_name == "net_weight_volume":
                checks.append(
                    ComplianceCheck(
                        item=item,
                        status="REVIEW_REQUIRED",
                        reason="NO_EVIDENCE_RETRIEVED",
                        message=(
                            "Trade measurement requirements need a separate "
                            "source, so no finding is made here."
                        ),
                    )
                )
            else:
                checks.append(
                    ComplianceCheck(
                        item=item,
                        status="COMPLIANT",
                        reason="SATISFIED",
                        message=f"{item} is present in the supplied label.",
                        citations=[_citation(request.jurisdiction)],
                    )
                )

        return self._result(checks)

    def check_claims(self, request: ClaimsCheckRequest) -> ComplianceResult:
        checks: list[ComplianceCheck] = []
        for claim in request.claims:
            label = claim.replace("_", " ").title()
            if claim == "low_fat" and self._fat_per_100g(request.nutrition_info) > 3:
                checks.append(
                    ComplianceCheck(
                        item=label,
                        status="NON_COMPLIANT",
                        reason="CONTRADICTED",
                        message="The declared fat exceeds 3 g per 100 g.",
                        recommendation="Remove the low fat claim or reformulate the product.",
                        citations=[_citation(request.jurisdiction)],
                    )
                )
            elif claim == "gluten_free":
                checks.append(
                    ComplianceCheck(
                        item=label,
                        status="REVIEW_REQUIRED",
                        reason="INSUFFICIENT_INPUT",
                        message="A nutrition panel cannot establish whether gluten is absent.",
                        recommendation="Provide ingredient and cross-contact evidence.",
                    )
                )
            elif claim == "good_source_of_protein":
                checks.append(
                    ComplianceCheck(
                        item=label,
                        status="REVIEW_REQUIRED",
                        reason="NOT_YET_SUPPORTED",
                        message="This Schedule 4 claim is not yet supported.",
                    )
                )
            else:
                checks.append(
                    ComplianceCheck(
                        item=label,
                        status="COMPLIANT",
                        reason="SATISFIED",
                        message="The supplied information supports this claim.",
                        citations=[_citation(request.jurisdiction)],
                    )
                )
        if not checks:
            checks.append(
                ComplianceCheck(
                    item="Claims",
                    status="REVIEW_REQUIRED",
                    reason="INSUFFICIENT_INPUT",
                    message="No claims were supplied for assessment.",
                )
            )
        return self._result(checks)

    def check_ingredients(self, request: IngredientsCheckRequest) -> ComplianceResult:
        if not request.ingredient_list.strip():
            check = ComplianceCheck(
                item="Ingredient list",
                status="NON_COMPLIANT",
                reason="NOT_PROVIDED",
                message="Ingredient list was not provided.",
                recommendation="Add an ingredient list.",
            )
        elif re.search(r"\b(?:E\d{3,4}|\d{3,4})\b", request.ingredient_list, re.I):
            check = ComplianceCheck(
                item="Food additives",
                status="REVIEW_REQUIRED",
                reason="NOT_YET_SUPPORTED",
                message="Schedule 15 additive checks are not yet supported.",
            )
        else:
            check = ComplianceCheck(
                item="Ingredient list",
                status="COMPLIANT",
                reason="SATISFIED",
                message="No unsupported additive declaration was detected.",
                citations=[_citation(request.jurisdiction)],
            )
        return self._result([check])

    def answer(
        self,
        question: str,
        jurisdiction: str,
        top_k: int,
    ) -> AnswerResult:
        return AnswerResult(
            answer=(
                "Allergens that apply to the product must be declared clearly "
                "using the required names."
            ),
            citations=[_citation(jurisdiction)],
            insufficient_evidence=False,
        )

    def extract_label(
        self,
        image_bytes: bytes,
        media_type: str,
    ) -> ExtractLabelResponse:
        return ExtractLabelResponse(
            product_name="",
            business_name_address="",
            ingredient_list="",
            allergen_declaration="",
            nutrition_information="",
            country_of_origin="",
            storage_instructions="",
            net_weight_volume="",
            date_marking="",
            lot_identification="",
        )

    @staticmethod
    def _fat_per_100g(panel: str) -> float:
        match = re.search(r"(?:fat(?:,?\s*total)?)[^\d]*(\d+(?:\.\d+)?)\s*g", panel, re.I)
        return float(match.group(1)) if match else 0.0

    @staticmethod
    def _result(checks: list[ComplianceCheck]) -> ComplianceResult:
        if any(check.status == "NON_COMPLIANT" for check in checks):
            status = "NON_COMPLIANT"
        elif any(check.status == "REVIEW_REQUIRED" for check in checks):
            status = "REVIEW_REQUIRED"
        else:
            status = "COMPLIANT"
        return ComplianceResult(
            status=status,
            summary=f"Completed {len(checks)} compliance check(s).",
            insufficient_evidence=bool(checks) and all(
                check.reason == "NO_EVIDENCE_RETRIEVED" for check in checks
            ),
            checks=checks,
        )
