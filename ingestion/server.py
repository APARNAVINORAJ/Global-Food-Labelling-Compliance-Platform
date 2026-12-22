"""
Development API for the AI pipeline.

A small FastAPI app so the frontend can be wired up and the pipeline demonstrated
before the production backend exists. It is not the production API: there is no
authentication, no quota enforcement and no database.

When the real backend is ready, the retrieval and generation modules move across
unchanged and this file is deleted.

    uvicorn server:app --reload --port 8000
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
import uuid
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from answer import generate
from claims_check import check_claims
from embedder import Embedder
from extract_label import ExtractionError, extract_label
from ingredient_check import check_ingredients
from label_check import FIELD_KEYS, check_label
from llm import get_llm
from retriever import Retriever
from store import LocalVectorStore
from vision import get_vision

load_dotenv()

logger = logging.getLogger(__name__)

INDEX_DIR = os.getenv("INDEX_DIR", "index")

# Fixed for development: the production backend is what actually meters
# plans and quota. This API only needs to shape the envelope correctly.
PLAN = "FREE"
REMAINING_QUERIES = 50

app = FastAPI(title="Regulatory Compliance Assistant, development API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_retriever: Retriever | None = None
_llm = None
_vision = None


def retriever() -> Retriever:
    global _retriever
    if _retriever is None:
        store = LocalVectorStore.load(INDEX_DIR)
        _retriever = Retriever(store, Embedder())
    return _retriever


def llm():
    global _llm
    if _llm is None:
        _llm = get_llm()
    return _llm


def vision():
    global _vision
    if _vision is None:
        _vision = get_vision()
    return _vision


def require_auth(authorization: str | None = Header(default=None)) -> None:
    """Every route except /health requires a bearer token.

    Cognito is not wired up yet, so there is no real verification: any
    non-empty token is accepted. The production backend is what actually
    authenticates.
    """
    if not authorization or not authorization.lower().startswith("bearer ") or not authorization[7:].strip():
        raise HTTPException(
            401,
            detail={"code": "UNAUTHENTICATED", "message": "Sign in to use the assistant."},
        )


# --- Status and reason translation -----------------------------------------
#
# The checker modules still speak PASS / WARNING / FAIL, and their internal
# vocabulary is out of scope for this round (it changes in Round 3, when the
# checkers emit reasons directly and this file is deleted). Translating that
# into the frozen wire contract happens only here.

STATUS_MAP = {
    "PASS": "COMPLIANT",
    "WARNING": "REVIEW_REQUIRED",
    "FAIL": "NON_COMPLIANT",
}


# Matches "was not provided", "were not provided" and "No X were provided"
# alike: "not?" is "no" or "not" as a whole word, followed by "provided"
# later in the same sentence.
NOT_PROVIDED_RE = re.compile(r"\bnot?\b[^.]*\bprovided\b")


def infer_reason(status: str, message: str) -> str:
    """Guess a reason code from a checker's status and message text.

    This is a temporary heuristic over message text, not a real signal: it
    exists only so the frontend has something to render this round. Round 3
    makes the checkers emit reasons directly and this function disappears
    with the rest of the file.
    """
    lower = message.lower()

    if status == "PASS":
        return "SATISFIED"

    if status == "FAIL":
        if NOT_PROVIDED_RE.search(lower) or "not found there" in lower:
            return "NOT_PROVIDED"
        return "CONTRADICTED"

    # WARNING
    if "not yet assessed" in lower or "not yet parsed" in lower:
        return "NOT_YET_SUPPORTED"
    if NOT_PROVIDED_RE.search(lower) or "reference food" in lower:
        return "INSUFFICIENT_INPUT"
    return "NO_EVIDENCE_RETRIEVED"


def translate_citation(c: dict) -> dict:
    return {
        "jurisdiction": c["jurisdiction"],
        "standard": c["standard"],
        "clause": c["clause"],
        "section_title": c["section_title"],
        "page_start": c["page_start"],
        "page_end": c["page_end"],
        "document_version": c["document_version"],
        # Not produced by retrieval yet; the field exists on the wire so the
        # production backend can start filling it without another contract
        # change.
        "relevance_score": None,
    }


def translate_check(check: dict) -> dict:
    status = STATUS_MAP[check["status"]]
    return {
        "item": check["item"],
        "status": status,
        "reason": infer_reason(check["status"], check["message"]),
        "message": check["message"],
        "recommendation": check.get("recommendation"),
        "citations": [translate_citation(c) for c in check["citations"]],
    }


def translate_compliance_result(result: dict, jurisdiction: str) -> dict:
    checks = [translate_check(c) for c in result["checks"]]
    return {
        "record_id": str(uuid.uuid4()),
        "jurisdiction": jurisdiction,
        "analysis": {
            "status": STATUS_MAP[result["overall_status"]],
            "summary": result["summary"],
            # No field on the old response says this directly; a field the
            # regulation couldn't be checked against comes back as a
            # REVIEW_REQUIRED check, so treat any among the checks as
            # insufficient evidence overall.
            "insufficient_evidence": any(c["reason"] == "NO_EVIDENCE_RETRIEVED" for c in checks),
            "checks": checks,
        },
        "plan": PLAN,
        "remaining_queries": REMAINING_QUERIES,
    }


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    jurisdiction: str = "FSANZ"
    top_k: int = Field(default=5, ge=1, le=15)


class CitationOut(BaseModel):
    jurisdiction: str
    standard: str
    clause: str | None
    section_title: str | None
    page_start: int | None
    page_end: int | None
    document_version: str | None
    relevance_score: float | None


class AskAnalysis(BaseModel):
    answer: str
    citations: list[CitationOut]
    insufficient_evidence: bool


class AskResponse(BaseModel):
    record_id: str
    jurisdiction: str
    analysis: AskAnalysis
    plan: str
    remaining_queries: int | None


class LabelCheckRequest(BaseModel):
    jurisdiction: str = "FSANZ"
    top_k: int = Field(default=3, ge=1, le=15)
    product_name: str = ""
    business_name_address: str = ""
    ingredient_list: str = ""
    allergen_declaration: str = ""
    nutrition_information: str = ""
    country_of_origin: str = ""
    storage_instructions: str = ""
    net_weight_volume: str = ""
    date_marking: str = ""
    lot_identification: str = ""

    def fields(self) -> dict:
        return {key: getattr(self, key) for key in FIELD_KEYS}


class CheckOut(BaseModel):
    item: str
    status: str
    reason: str
    message: str
    recommendation: str | None
    citations: list[CitationOut]


class ComplianceAnalysisResult(BaseModel):
    status: str
    summary: str
    insufficient_evidence: bool
    checks: list[CheckOut]


class ComplianceResponse(BaseModel):
    record_id: str
    jurisdiction: str
    analysis: ComplianceAnalysisResult
    plan: str
    remaining_queries: int | None


class ClaimsCheckRequest(BaseModel):
    jurisdiction: str = "FSANZ"
    product_name: str = ""
    product_type: str = ""
    nutrition_info: str = ""
    claims: list[str] = []


class IngredientsCheckRequest(BaseModel):
    jurisdiction: str = "FSANZ"
    ingredient_list: str = ""
    product_name: str = ""
    allergen_declaration: str = ""


# Label photo extraction.
#
# Transcription only: the ten fields as printed, for the user to correct before
# /compliance/analyse runs. There is deliberately no status, summary or
# citation on this response, because nothing here has been checked against
# the regulation.
MAX_IMAGE_BYTES = 8 * 1024 * 1024

ACCEPTED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}


class ExtractLabelResponse(BaseModel):
    product_name: str
    business_name_address: str
    ingredient_list: str
    allergen_declaration: str
    nutrition_information: str
    country_of_origin: str
    storage_instructions: str
    net_weight_volume: str
    date_marking: str
    lot_identification: str


def load_index_manifest() -> dict:
    """The provenance sidecar build_index.py writes next to chunks.json and
    vectors.npy. When two people see different answers to the same question,
    comparing this is the first thing worth doing."""
    manifest_path = Path(INDEX_DIR) / "manifest.json"
    if not manifest_path.exists():
        return {}
    try:
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


@app.get("/health")
def health() -> dict:
    try:
        count = retriever().store.count()
    except FileNotFoundError:
        raise HTTPException(
            503,
            detail={
                "code": "RETRIEVAL_UNAVAILABLE",
                "message": f"No index found at {INDEX_DIR}. Run build_index.py first.",
            },
        )

    manifest = load_index_manifest()
    response = {"status": "ok", "chunks": count, "index_dir": INDEX_DIR}
    if "extractor" in manifest:
        response["extractor"] = manifest["extractor"]
    if "embedding_model" in manifest:
        response["embedding_model"] = manifest["embedding_model"]
    return response


@app.post("/chat/ask", response_model=AskResponse, dependencies=[Depends(require_auth)])
def ask(req: AskRequest) -> AskResponse:
    try:
        hits = retriever().search(req.question, jurisdiction=req.jurisdiction, k=req.top_k)
    except FileNotFoundError:
        raise HTTPException(
            503,
            detail={
                "code": "RETRIEVAL_UNAVAILABLE",
                "message": f"No index found at {INDEX_DIR}. Run build_index.py first.",
            },
        )

    try:
        result = generate(req.question, hits, llm(), req.jurisdiction)
    except RuntimeError as e:
        raise HTTPException(502, detail={"code": "MODEL_UNAVAILABLE", "message": str(e)})
    except Exception as e:
        raise HTTPException(
            502, detail={"code": "MODEL_UNAVAILABLE", "message": f"Language model call failed: {e}"}
        )

    return AskResponse(
        record_id=str(uuid.uuid4()),
        jurisdiction=result.jurisdiction,
        analysis=AskAnalysis(
            answer=result.answer,
            citations=[translate_citation(asdict(c)) for c in result.citations],
            insufficient_evidence=result.insufficient_evidence,
        ),
        plan=PLAN,
        remaining_queries=REMAINING_QUERIES,
    )


@app.post(
    "/compliance/analyse", response_model=ComplianceResponse, dependencies=[Depends(require_auth)]
)
def check_label_endpoint(req: LabelCheckRequest) -> ComplianceResponse:
    try:
        result = check_label(req.fields(), retriever(), llm(), req.jurisdiction)
    except FileNotFoundError:
        raise HTTPException(
            503,
            detail={
                "code": "RETRIEVAL_UNAVAILABLE",
                "message": f"No index found at {INDEX_DIR}. Run build_index.py first.",
            },
        )
    except RuntimeError as e:
        raise HTTPException(502, detail={"code": "MODEL_UNAVAILABLE", "message": str(e)})
    except Exception as e:
        raise HTTPException(
            502, detail={"code": "MODEL_UNAVAILABLE", "message": f"Language model call failed: {e}"}
        )

    return translate_compliance_result(result.to_dict(), req.jurisdiction)


@app.post(
    "/compliance/claims", response_model=ComplianceResponse, dependencies=[Depends(require_auth)]
)
def check_claims_endpoint(req: ClaimsCheckRequest) -> ComplianceResponse:
    try:
        result = check_claims(
            req.product_name,
            req.product_type,
            req.nutrition_info,
            req.claims,
            retriever(),
            llm(),
            req.jurisdiction,
        )
    except FileNotFoundError:
        raise HTTPException(
            503,
            detail={
                "code": "RETRIEVAL_UNAVAILABLE",
                "message": f"No index found at {INDEX_DIR}. Run build_index.py first.",
            },
        )
    except RuntimeError as e:
        raise HTTPException(502, detail={"code": "MODEL_UNAVAILABLE", "message": str(e)})
    except Exception as e:
        raise HTTPException(
            502, detail={"code": "MODEL_UNAVAILABLE", "message": f"Language model call failed: {e}"}
        )

    return translate_compliance_result(result.to_dict(), req.jurisdiction)


@app.post(
    "/compliance/ingredients",
    response_model=ComplianceResponse,
    dependencies=[Depends(require_auth)],
)
def check_ingredients_endpoint(req: IngredientsCheckRequest) -> ComplianceResponse:
    try:
        result = check_ingredients(
            req.ingredient_list,
            retriever(),
            llm(),
            req.jurisdiction,
            product_name=req.product_name,
            allergen_declaration=req.allergen_declaration,
        )
    except FileNotFoundError:
        raise HTTPException(
            503,
            detail={
                "code": "RETRIEVAL_UNAVAILABLE",
                "message": f"No index found at {INDEX_DIR}. Run build_index.py first.",
            },
        )
    except RuntimeError as e:
        raise HTTPException(502, detail={"code": "MODEL_UNAVAILABLE", "message": str(e)})
    except Exception as e:
        raise HTTPException(
            502, detail={"code": "MODEL_UNAVAILABLE", "message": f"Language model call failed: {e}"}
        )

    return translate_compliance_result(result.to_dict(), req.jurisdiction)


@app.post(
    "/labelling/image", response_model=ExtractLabelResponse, dependencies=[Depends(require_auth)]
)
async def extract_label_endpoint(
    file: UploadFile = File(...),
) -> ExtractLabelResponse:
    """Read the ten label fields off a photograph.

    This endpoint does not check compliance and never will. It returns what
    was printed on the label so the user can correct it and then run
    /compliance/analyse, which is the only path that produces a verdict, and
    only from retrieved regulatory text.
    """
    started = time.perf_counter()

    media_type = (file.content_type or "").split(";")[0].strip().lower()
    if media_type not in ACCEPTED_IMAGE_TYPES:
        raise HTTPException(
            415,
            detail={
                "code": "INVALID_REQUEST",
                "message": (
                    f"Unsupported image type '{file.content_type or 'unknown'}'. "
                    "Upload a JPEG, PNG or WebP photograph of the label."
                ),
            },
        )

    image_bytes = await file.read()
    if not image_bytes:
        raise HTTPException(
            400, detail={"code": "INVALID_REQUEST", "message": "The uploaded file was empty."}
        )
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise HTTPException(
            413,
            detail={
                "code": "INVALID_REQUEST",
                "message": (
                    f"The image is {len(image_bytes) / 1_048_576:.1f}MB. "
                    "The limit is 8MB, so use a smaller or more compressed photograph."
                ),
            },
        )

    try:
        result = extract_label(image_bytes, media_type, vision())
    except ExtractionError as e:
        raise HTTPException(422, detail={"code": "INVALID_REQUEST", "message": str(e)})
    except RuntimeError as e:
        raise HTTPException(502, detail={"code": "MODEL_UNAVAILABLE", "message": str(e)})
    except Exception as e:
        raise HTTPException(
            502, detail={"code": "MODEL_UNAVAILABLE", "message": f"Image model call failed: {e}"}
        )

    # Model and token usage is cost data, not user-facing: the production
    # backend persists it rather than returning it on the wire, so this dev
    # API only logs it here.
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    logger.info(
        "label extraction: model=%s input_tokens=%d output_tokens=%d elapsed_ms=%d",
        result.model,
        result.input_tokens,
        result.output_tokens,
        elapsed_ms,
    )

    return ExtractLabelResponse(**result.fields)
