# Backend Architecture and Development Guide

Last updated: 21 October 2026

## 1. Overview

The Global Food Labelling Compliance backend is a Python 3.12 and FastAPI application. It provides authentication, regulatory question answering, food-label compliance checks, label-image transcription, customer access requests, subscription usage control, result persistence, and access to stored regulatory documents.

The production backend integrates with:

- PostgreSQL or Amazon RDS for application data.
- AWS Cognito for user authentication and role assignment.
- Amazon Bedrock Nova Lite for text generation and image transcription.
- Amazon Titan Text Embeddings V2 for 1,024-dimensional embeddings.
- Pinecone for FSANZ regulatory vector search.
- Amazon S3 for original regulatory documents.
- AWS Secrets Manager for deployment database credentials.

The active AI implementation is under `app/services/ai/`. Some earlier Bedrock and compliance-analysis modules remain in the repository for compatibility and tests but are not connected to the current production routes.

## 2. High-level architecture

```mermaid
flowchart LR
    FE[React frontend] -->|/api requests and Cognito access token| API[FastAPI backend]
    API --> COG[AWS Cognito]
    API --> DB[(PostgreSQL / RDS)]
    API --> AIS[Compliance AI service]
    AIS --> EMB[Amazon Titan embeddings]
    EMB --> PC[(Pinecone)]
    PC --> AIS
    AIS --> LLM[Amazon Nova Lite]
    API --> S3[(S3 regulatory documents)]
```

The backend is separated into layers:

- `api/` handles HTTP requests and responses.
- `auth/` validates Cognito tokens and resolves local users.
- `schemas/` defines validated request and response contracts.
- `models/` defines PostgreSQL tables.
- `services/` contains business rules and cloud integrations.
- `services/ai/` contains the active grounded AI pipeline.
- `migrations/` contains Alembic database migrations.
- `scripts/` contains operational AWS utilities.
- `tests/` contains unit and integration tests.

## 3. Application startup

`app/main.py` creates the FastAPI application, configures CORS, installs the common validation-error response, and mounts the routers.

The backend starts with:

```powershell
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

At startup:

1. `app/core/config.py` loads environment variables through `python-dotenv`.
2. `app/models/database.py` resolves the database URL and creates the SQLAlchemy engine.
3. FastAPI creates the application and middleware.
4. Routers are mounted.
5. Uvicorn begins accepting requests.

Bedrock and Pinecone clients used by the active AI service are created lazily. Importing the application does not call those services.

## 4. API routes

Most application routes are mounted under `/api`. Health routes remain at `/health`, and the regulations router already carries `/api/v1` in its own prefix.

| Method and path | Access | Purpose |
| --- | --- | --- |
| `GET /` | Public | API status |
| `GET /health` | Public | Application health |
| `GET /health/db` | Public | PostgreSQL connectivity |
| `GET /api/chat` | Public | Chat-module status |
| `POST /api/chat/ask` | User | Grounded regulatory question answering |
| `GET /api/compliance` | Public | Compliance-module status |
| `GET /api/compliance/me` | User | Current local user and role |
| `POST /api/compliance/analyse` | User | Ten-field label compliance check |
| `POST /api/compliance/claims` | User | Nutrition and marketing claim checks |
| `POST /api/compliance/ingredients` | User | Ingredient-list checks |
| `GET /api/labelling` | Public | Labelling-module status |
| `POST /api/labelling/manual` | Public | Normalise manually entered label data |
| `POST /api/labelling/image` | User | Transcribe ten fields from a label image |
| `POST /api/labelling/document` | Public | Extract label text from PDF or DOCX |
| `GET /api/nutrition` | Public | Nutrition-module status |
| `POST /api/access-requests` | Public | Submit a customer access request |
| `GET /api/access-requests` | Admin | List access requests |
| `POST /api/access-requests/{id}/approve` | Admin | Approve and provision a Cognito user |
| `POST /api/access-requests/{id}/reject` | Admin | Reject an access request |
| `GET /api/v1/regulations/storage/status` | Public | Check regulatory S3 storage |
| `GET /api/v1/regulations/{country_code}` | Public | List regulatory documents |

FastAPI also exposes interactive OpenAPI documentation at `/docs`.

## 5. Authentication and authorisation

Authentication is implemented by `app/auth/cognito.py` and `app/auth/dependencies.py`.

For a protected request:

1. The frontend sends the Cognito access token as `Authorization: Bearer <token>`.
2. `CognitoTokenVerifier` loads the Cognito JSON Web Key and verifies the RS256 signature.
3. The verifier checks the issuer, expiry, subject, token type, and application client ID.
4. The backend requires membership in the configured `User` or `Admin` Cognito group.
5. `get_current_user()` locates the local PostgreSQL user by Cognito subject.
6. If no local record exists, the backend obtains the email and creates the local user.
7. The local role is synchronised with Cognito group membership.
8. Inactive local users are rejected.

`get_current_admin_user()` adds the local `ADMIN` role requirement for administrator endpoints.

Authentication failures use structured codes including `UNAUTHENTICATED`, `TOKEN_EXPIRED`, `ACCESS_NOT_APPROVED`, `USER_INACTIVE`, and `ADMIN_REQUIRED`.

## 6. Regulatory question-answering flow

`POST /api/chat/ask` uses the following flow:

```mermaid
flowchart TD
    Q[Question] --> V[Validate and authenticate]
    V --> U[Check subscription and quota]
    U --> P[Plan complementary search queries]
    P --> E[Generate Titan embeddings]
    E --> S[Search Pinecone]
    S --> R[Reciprocal-rank fusion]
    R --> N[Fetch neighbouring chunks]
    N --> C[Build regulatory context]
    C --> G[Nova Lite generates answer]
    G --> X[Parse USED excerpt numbers]
    X --> T[Build citations from metadata]
    T --> I{Insufficient evidence?}
    I -->|No| D[Consume one query]
    I -->|Yes| F[Do not consume a query]
    D --> O[Return response]
    F --> O
```

### 6.1 Query planning

`app/services/ai/query_planning.py` keeps the original question and asks the model for up to three complementary retrieval queries. These queries target useful regulatory angles such as definitions, rules, tables, schedules, conditions, exceptions, and exhaustive lists. Query planning does not provide answer evidence.

### 6.2 Embeddings and Pinecone

`app/services/embedding_service.py` invokes Amazon Titan Text Embeddings V2. Indexing and querying must use the same settings:

- Model: `amazon.titan-embed-text-v2:0`
- Dimensions: `1024`
- Normalisation: enabled
- Pinecone metric: cosine

`app/services/semantic_retrieval.py` filters results by jurisdiction. Its `search_many()` method searches multiple formulations, combines their rankings using reciprocal-rank fusion, deduplicates chunks, and retrieves neighbouring chunks. Neighbours preserve regulatory sections and tables split across chunk boundaries.

### 6.3 Grounded generation and citations

`app/services/ai/answer.py` instructs the model to use only retrieved regulatory excerpts. The model ends its response with a `USED:` line naming the excerpts it actually used.

`app/services/ai/citations.py` builds citations from stored Pinecone metadata. Standard, clause, page, version, and jurisdiction values are never taken from model-generated text. A chunk without a regulatory container does not produce a citation.

If no evidence is available, the response sets `insufficient_evidence` to `true`. This response does not consume a user query.

The chat endpoint currently generates a response UUID but does not persist chat answers in `compliance_records`.

## 7. Compliance checks

The routes depend on the `ComplianceAiService` protocol in `app/services/ai/protocol.py`. The real implementation is `AiComplianceService` in `app/services/ai/service.py`.

The five service methods are:

```python
check_label(request)
check_claims(request)
check_ingredients(request)
answer(question, jurisdiction, top_k)
extract_label(image_bytes, media_type)
```

The service converts internal AI result objects into the Pydantic contract in `app/schemas/integration.py`.

### 7.1 Label checks

`app/services/ai/label_check.py` checks:

1. Product name
2. Business name and address
3. Ingredient list
4. Allergen declaration
5. Nutrition information
6. Country of origin
7. Storage instructions
8. Net weight or volume
9. Date marking
10. Lot identification

Each supplied field has its own regulatory retrieval query. Missing fields are marked `NON_COMPLIANT` with reason `NOT_PROVIDED`. A supplied field without supporting regulatory evidence becomes `REVIEW_REQUIRED` with reason `NO_EVIDENCE_RETRIEVED`.

### 7.2 Claims checks

`app/services/ai/claims_check.py` supports low fat, reduced fat, fat free, low sugar, no added sugar, good source of protein, high in fibre, low sodium, gluten free, and light claims.

Some claims require information outside a nutrition panel. Comparative, gluten-free, and processing-dependent claims are decided locally as `REVIEW_REQUIRED` when the necessary evidence is missing.

### 7.3 Ingredient checks

`app/services/ai/ingredient_check.py`:

- Splits top-level ingredients without breaking bracketed compound ingredients.
- Resolves recognised E numbers and INS codes.
- Normalises selected American spellings to Australian spelling.
- Checks ingredient listing, descending order, compound ingredients, percentage labelling, and allergens.
- Flags additive permissions as `NOT_YET_SUPPORTED` for manual review.

### 7.4 Status and reason vocabulary

Statuses are:

- `COMPLIANT`
- `NON_COMPLIANT`
- `REVIEW_REQUIRED`

Reasons are:

- `SATISFIED`
- `NOT_PROVIDED`
- `CONTRADICTED`
- `NO_EVIDENCE_RETRIEVED`
- `INSUFFICIENT_INPUT`
- `NOT_YET_SUPPORTED`

## 8. Label image and document processing

### 8.1 Image extraction

`POST /api/labelling/image` accepts JPEG, PNG, and WebP files up to 8 MB.

The route validates the upload asynchronously, resets the file position, reads the bytes, and runs the synchronous AI extraction method in FastAPI's thread pool. `app/services/ai/vision.py` reduces the longest image edge to 1,500 pixels and sends it to the configured Bedrock vision model.

`app/services/ai/extract_label.py` transcribes the same ten fields used by the compliance checker. It performs transcription only and does not judge compliance.

### 8.2 Document extraction

`POST /api/labelling/document` accepts PDF and DOCX files up to 10 MB. `pypdf` reads PDF text, and `python-docx` reads DOCX paragraphs. The result is returned as normalised `FoodLabelData`.

### 8.3 Manual entry

`POST /api/labelling/manual` removes excess whitespace, removes duplicate list values, normalises the country code, and records the source as manual input.

## 9. Subscription and usage control

`app/services/access_control.py` supports free and premium access.

- An active premium subscription has unlimited queries.
- A free user has a configurable allowance.
- The current default free allowance is **100 queries**.
- `FREE_QUERY_ALLOWANCE` can override the default per environment.
- Only successful, grounded queries consume allowance.
- Completely insufficient-evidence results do not consume allowance.
- A mixed result with completed checks is chargeable.

The `e3b7c9d2a4f6` migration updates existing records that still have the former allowance of 5 to 100. Other custom allowance values are preserved.

## 10. Compliance persistence

`app/services/compliance_persistence.py` writes structured compliance results to the `compliance_records` table.

The stored record contains:

- User ID
- Jurisdiction
- Submitted request payload
- Overall status
- Summary
- Checks as JSON
- Citations as JSON
- Creation timestamp

Persistence and quota updates happen after AI processing. Database failures are translated to the `DATABASE_UNAVAILABLE` API error.

## 11. Customer access workflow

`app/api/access_requests.py` and `app/services/cognito_provisioning.py` implement the access workflow:

1. A customer submits their name, work email, and company.
2. PostgreSQL stores a `PENDING` request.
3. An administrator lists pending requests.
4. The administrator approves or rejects the request.
5. Approval calls Cognito `AdminCreateUser`.
6. The user is added to the configured `User` group.
7. Cognito emails a temporary password.
8. The database request becomes `PROVISIONED`.
9. The customer completes Cognito's `NEW_PASSWORD_REQUIRED` flow during first sign-in.

Duplicate public submissions receive the same neutral response and do not disclose whether an email already exists. Provisioning failures are stored as `FAILED` and can be retried.

## 12. Database models

The SQLAlchemy models are:

- `User`: local identity, Cognito subject, email, role, status, and timestamps.
- `UserSubscription`: free or premium subscription and lifecycle status.
- `UserUsage`: query count, allowance, and usage period.
- `ComplianceRecord`: persisted request, checks, citations, and result status.
- `AccessRequest`: customer request and Cognito provisioning state.

`app/models/database.py` creates the SQLAlchemy engine with `pool_pre_ping=True`, provides the declarative base, and yields a request-scoped session through `get_db()`.

## 13. Database migrations

The Alembic migration chain is:

```text
3f595371408c  create users
    -> 8d2f5c1a7b9e  create subscriptions and usage
    -> c7a4d2e9f301  create compliance records
    -> a4c8e21f7b10  add Cognito identity
    -> d1e4f7a9b2c3  create access requests
    -> e3b7c9d2a4f6  increase free allowance to 100
```

Apply migrations with:

```powershell
cd backend
alembic upgrade head
```

## 14. Regulatory storage and indexing

`app/services/regulatory_storage.py` lists and retrieves original documents from S3. Australia is currently the supported country.

`app/services/regulatory_processing.py` cleans text and can split documents into overlapping chunks. The validated FSANZ production corpus is stored as a committed chunks file under `ingestion/`; it should be indexed without re-parsing because different `pdftotext` versions previously produced different chunk counts.

The Pinecone indexer is `ingestion/index_corpus.py`. The validated corpus contains 3,163 chunks. Indexing is batched, retried, and resumable. The target namespace should always be supplied explicitly and must match the namespace configured in the deployed backend.

## 15. Configuration

Configuration is loaded by `app/core/config.py`.

Important environment variables include:

```text
APP_ENV
DEBUG
CORS_ALLOWED_ORIGINS

POSTGRES_HOST
POSTGRES_PORT
POSTGRES_DB
POSTGRES_USER
POSTGRES_PASSWORD
DATABASE_SECRET_NAME

AWS_REGION
BEDROCK_MODEL_ID
BEDROCK_VISION_MODEL_ID
BEDROCK_EMBEDDING_MODEL_ID
BEDROCK_EMBEDDING_DIMENSIONS
BEDROCK_EMBEDDING_NORMALIZE

PINECONE_API_KEY
PINECONE_INDEX_NAME
PINECONE_NAMESPACE

COGNITO_USER_POOL_ID
COGNITO_CLIENT_ID
COGNITO_REGION
COGNITO_USER_GROUP
COGNITO_ADMIN_GROUP

REGULATORY_S3_BUCKET
REGULATORY_S3_PREFIX
FREE_QUERY_ALLOWANCE
```

Local development uses `POSTGRES_*` values. In AWS, the database host, port, and database name may come from ECS while the username and password come from Secrets Manager.

Secrets must not be committed to the repository. Use `backend/.env.example` only as a template.

## 16. Error handling

The main structured API errors are:

| HTTP status | Code | Meaning |
| --- | --- | --- |
| 401 | `UNAUTHENTICATED` | Missing or invalid access token |
| 401 | `TOKEN_EXPIRED` | Cognito token expired |
| 402 | `QUOTA_EXCEEDED` | Free allowance exhausted |
| 403 | `ACCESS_NOT_APPROVED` | Cognito user is outside approved groups |
| 403 | `ADMIN_REQUIRED` | Administrator route used by a normal user |
| 422 | `INVALID_REQUEST` | Request validation failed |
| 502 | `MODEL_UNAVAILABLE` | Bedrock could not complete the operation |
| 503 | `RETRIEVAL_UNAVAILABLE` | Pinecone or embeddings unavailable |
| 503 | `DATABASE_UNAVAILABLE` | Database operation failed |
| 503 | `COGNITO_PROVISIONING_FAILED` | Approved user could not be provisioned |

## 17. Local development

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
python -m uvicorn app.main:app --reload --port 8000
```

Run tests with:

```powershell
python -m pytest -q
```

The current suite contains 231 passing tests after the query-allowance change.

## 18. Docker and AWS deployment

`backend/Dockerfile` uses Python 3.12 slim, installs `requirements.txt`, copies the backend, exposes port 8000, and launches Uvicorn.

In AWS:

- ECS runs the container.
- An Application Load Balancer routes backend traffic.
- RDS provides PostgreSQL.
- Cognito provides authentication.
- Bedrock provides generation, vision, and embeddings.
- Pinecone provides regulatory retrieval.
- S3 holds original regulatory documents.
- Secrets Manager holds deployment secrets.
- The ECS task role grants Bedrock, Cognito, S3, and Secrets Manager access.

Database migrations must be applied as part of deployment when a new migration is introduced.

## 19. Testing

Tests cover:

- FastAPI routes and error envelopes.
- Cognito JWT verification and user provisioning.
- Administrator access control.
- Subscription and quota behaviour.
- Database configuration and Secrets Manager.
- S3 regulatory storage.
- Titan embedding requests.
- Pinecone indexing, batching, retry, namespace filtering, rank fusion, and neighbours.
- Bedrock text and vision adapters.
- Label, claim, ingredient, and question-answering logic.
- Citation construction and insufficient-evidence behaviour.
- Compliance persistence and access-request provisioning.

External services are replaced with fakes in automated tests, so the suite runs without real AWS or Pinecone credentials.

## 20. Current limitations and follow-up work

- Australia and FSANZ are the currently populated regulatory scope.
- The nutrition router is still a status endpoint.
- Chat answers are not yet persisted.
- Some Schedule chunks have no clause-level metadata, so their citations are less precise.
- Additive permission levels remain a manual-review area.
- There is no formal regulatory-answer evaluation harness yet.
- Earlier AI modules remain alongside the active `app/services/ai/` pipeline and could be removed after confirming no remaining consumers.
- The authentication policy for manual and document label endpoints should be reviewed because image extraction currently requires authentication while those two endpoints do not.
- Production configuration must explicitly set the Pinecone namespace and query allowance.

## 21. Development history

The backend developed through these stages:

1. FastAPI, health checks, PostgreSQL, SQLAlchemy, and users.
2. Subscription and usage tracking.
3. AWS configuration, Secrets Manager, S3, and Bedrock connectivity.
4. Regulatory processing, Titan embeddings, and Pinecone retrieval.
5. Compliance-result persistence.
6. Cognito token verification and local user provisioning.
7. Frozen frontend/backend/AI request and response contracts.
8. Real AI service wiring for chat, labels, claims, ingredients, and extraction.
9. Customer access requests and administrator Cognito provisioning.
10. Pinecone corpus indexing and namespace correction.
11. Generic retrieval improvements using query planning, rank fusion, and neighbouring chunks.
12. Increase of the default free query allowance from 5 to 100.
