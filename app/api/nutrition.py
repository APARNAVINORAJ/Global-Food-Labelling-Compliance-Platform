from fastapi import APIRouter

router = APIRouter(
    prefix="/nutrition",
    tags=["Nutrition"],
)


@router.get("")
def nutrition_status():
    return {
        "status": "ready",
        "module": "nutrition",
    }