from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.access_requests import router as access_requests_router
from app.api.chat import router as chat_router
from app.api.compliance import router as compliance_router
from app.api.health import router as health_router
from app.api.labelling import router as labelling_router
from app.api.nutrition import router as nutrition_router
from app.api.regulatory import router as regulatory_router
from app.core.config import get_cors_allowed_origins


app = FastAPI(
    title="Global Food Labelling Compliance API",
    description="Backend API for the Global Food Labelling Compliance application.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_allowed_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def invalid_request_handler(request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={
            "detail": {
                "code": "INVALID_REQUEST",
                "message": "Request validation failed.",
            }
        },
    )

app.include_router(health_router)
app.include_router(access_requests_router, prefix="/api")
app.include_router(chat_router, prefix="/api")
app.include_router(compliance_router, prefix="/api")
app.include_router(labelling_router, prefix="/api")
app.include_router(nutrition_router, prefix="/api")
app.include_router(regulatory_router)


@app.get("/", tags=["Root"])
def root():
    return {
        "status": "success",
        "message": "Global Food Labelling Compliance API is running",
    }
