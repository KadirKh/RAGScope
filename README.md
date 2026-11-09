<div align="center">

# RAGScope

### Evidence-grounded document intelligence for local PDF knowledge bases

Upload PDFs, ask questions in natural language, and inspect the retrieved passages
behind each answer. RAGScope combines dense semantic search, BM25 keyword search,
and citation-checked generation in a small FastAPI + React application.

<a href="#quick-start">Quick start</a> ·
<a href="#architecture">Architecture</a> ·
<a href="#api-reference">API</a> ·
<a href="#testing">Testing</a>

<br />

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=111827)
![TypeScript](https://img.shields.io/badge/TypeScript-5.7-3178C6?logo=typescript&logoColor=white)
![FAISS](https://img.shields.io/badge/FAISS-vector_search-0467DF)
![Gemini](https://img.shields.io/badge/Google_Gemini-generation-4285F4?logo=google&logoColor=white)

</div>

> **Project status:** RAGScope is a development-oriented application. The repository
> contains a working local ingestion, retrieval, generation, and evidence-review flow.
> It does not include a deployment configuration, benchmark dataset, or automatic
> evaluation runner.

## Contents

- [Overview](#overview)
- [Features](#features)
- [Screenshots](#screenshots)
- [Architecture](#architecture)
- [How it works](#how-it-works)
- [Technology stack](#technology-stack)
- [Project structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Running the application](#running-the-application)
- [API reference](#api-reference)
- [Retrieval pipeline](#retrieval-pipeline)
- [Citation and evidence](#citation-and-evidence)
- [Evaluation](#evaluation)
- [Persistence](#persistence)
- [Testing](#testing)
- [Security considerations](#security-considerations)
- [Limitations and roadmap](#limitations-and-roadmap)
- [Contributing](#contributing)
- [License and acknowledgements](#license-and-acknowledgements)

## Overview

RAGScope is an evidence-grounded question-answering application for collections of
uploaded PDF documents. It is intended for developers, researchers, students, and
teams who need to explore source material while retaining a visible path from an
answer back to the supporting page and chunk.

An ordinary LLM response is generated from a model's learned parameters and may
sound convincing without being supported by a user's documents. RAGScope instead
retrieves relevant passages from the uploaded corpus, supplies those passages to
Google Gemini, and rejects answers whose citations do not refer to the supplied
context. This does not guarantee factual correctness, but it makes the evidence
used for a response inspectable.

## Features

| Capability | What it provides |
| --- | --- |
| PDF knowledge sources | Upload `.pdf` files with a default 25 MB limit and track processing status. |
| Page-aware extraction | PyMuPDF extracts text page by page and preserves 1-based page numbers. |
| Deterministic chunking | Each page is split into 1,000-character windows with 150-character overlap; chunks never cross page boundaries. |
| Dense retrieval | `all-MiniLM-L6-v2` produces normalized 384-dimensional embeddings queried through FAISS `IndexFlatIP`. |
| Keyword retrieval | BM25Okapi provides lexical matching using lowercase Unicode word tokens. |
| Hybrid ranking | Dense and keyword results are combined with Reciprocal Rank Fusion (RRF, default `k=60`). |
| Grounded generation | Google Gemini receives only the question and retrieved source context. |
| Citation validation | Bracketed source IDs such as `[S1]` are checked against the context supplied to the model. |
| Evidence review | The React interface renders answer citations as interactive controls and highlights the corresponding source card, filename, page, chunk, and passage. |
| Document management | List, inspect, upload, and delete documents; deletion rebuilds the active indexes. |
| Index operations | Inspect dense/BM25 readiness and rebuild persisted retrieval generations. |
| Saved metrics | Display numeric metrics from a saved `data/evaluation/metrics.json` report when one is present. |
| Recovery | SQLite metadata and validated FAISS generations are restored at startup; invalid generations are rebuilt. |

## Screenshots

No tracked application screenshots are currently included in the repository. This
section is intentionally not presenting fabricated images. Add screenshots here
when a stable UI capture is available, ideally showing:

1. The Research page with a grounded answer and selected source.
2. The Documents page with upload and document status.
3. The Evaluations or System page.

## Architecture

```mermaid
flowchart LR
    U[User] --> FE[React + TypeScript frontend]
    FE --> API[FastAPI backend]
    API --> ING[Document ingestion]
    ING --> PDF[PyMuPDF page extraction]
    PDF --> CH[Page-aware chunking]
    CH --> EMB[MiniLM embeddings]
    EMB --> FAISS[FAISS IndexFlatIP]
    CH --> BM25[BM25Okapi keyword index]
    FAISS --> HY[Hybrid retrieval]
    BM25 --> HY
    HY --> CTX[Context builder]
    CTX --> GEM[Google Gemini]
    GEM --> CV[ Citation validation ]
    CV --> OUT[Grounded answer + source metadata]
    OUT --> FE
```

The backend is organized around ingestion, retrieval, generation, and persistence
modules. SQLite stores document/chunk metadata and index manifests. FAISS files are
stored as versioned generations; BM25 is reconstructed in memory from the active
chunk catalog.

## How it works

### Document ingestion

```mermaid
sequenceDiagram
    participant User
    participant API as FastAPI
    participant PDF as PyMuPDF
    participant Store as SQLite + indexes
    User->>API: POST /documents/upload (PDF)
    API->>API: Validate extension, signature, and size
    API->>PDF: Extract text per page
    PDF-->>API: Page text with 1-based numbers
    API->>API: Create overlapping page-local chunks
    API->>Store: Persist document and chunks
    API->>Store: Build dense and BM25 indexes
    Store-->>API: Activate validated generation
    API-->>User: Status, page count, chunk count
```

1. The client submits a PDF as multipart form data.
2. The backend checks the filename, PDF signature, and configured size limit.
3. PyMuPDF extracts text one page at a time.
4. Non-empty pages are split into page-local chunks.
5. The same chunks are indexed for semantic and lexical search.
6. Document metadata and a validated retrieval generation are persisted.

### Question answering

```mermaid
flowchart TD
    Q[Question + top_k] --> D[MiniLM query embedding]
    Q --> K[BM25 query tokens]
    D --> DS[Dense top-k results]
    K --> KS[Keyword top-k results]
    DS --> RRF[Reciprocal Rank Fusion]
    KS --> RRF
    RRF --> C[Context builder: S1, S2, ...]
    C --> L[Gemini grounded prompt]
    L --> V{Citations valid?}
    V -- yes --> A[Answer + citations + source metadata]
    V -- no --> E[Explicit generation error]
    A --> UI[Frontend source navigation]
```

1. The question is searched through both retrievers.
2. The two ranked lists are fused and limited to `top_k` results.
3. The context builder assigns request-local source IDs (`S1`, `S2`, ...).
4. Gemini is instructed to answer only from the supplied source text.
5. The backend validates every cited source ID, or requires an explicit
   insufficient-evidence response.
6. The frontend displays the answer and lets the user jump to the matching evidence.

## Technology stack

| Area | Technology | Role in this repository |
| --- | --- | --- |
| Frontend | React 18, TypeScript | Application UI and typed API client |
| Frontend tooling | Vite, Tailwind CSS, PostCSS | Development server, build, and styling |
| Backend | FastAPI, Uvicorn | HTTP API and local application server |
| Configuration | Pydantic Settings, python-dotenv | Environment-backed settings and validation |
| PDF processing | PyMuPDF | Page-level text extraction |
| Semantic retrieval | Sentence Transformers (`all-MiniLM-L6-v2`), NumPy | Normalized chunk and query embeddings |
| Vector search | FAISS CPU | Inner-product dense index |
| Keyword retrieval | `rank-bm25` | BM25Okapi lexical ranking |
| Generation | Google GenAI SDK | Gemini answer generation |
| Persistence | SQLite | Documents, chunks, manifests, and metadata |
| Testing | pytest, Vitest, Testing Library | Backend and frontend test suites |
| Quality | Ruff, TypeScript compiler | Python linting and frontend type checking |

## Project structure

```text
RAGScope/
├── backend/
│   ├── app/
│   │   ├── core/                 # Settings and environment validation
│   │   ├── generation/           # Context building, Gemini client, RAG pipeline
│   │   ├── ingestion/            # PDF extraction and page-local chunking
│   │   ├── persistence/          # SQLite connection and document repository
│   │   ├── retrieval/            # Embeddings, FAISS, BM25, hybrid search, persistence
│   │   └── main.py               # FastAPI app, lifecycle, routes, error mapping
│   └── tests/                    # API, ingestion, retrieval, generation, persistence tests
├── frontend/
│   ├── src/
│   │   ├── components/           # Research, documents, system, evaluation UI
│   │   ├── api.ts                # Typed HTTP client and API validation
│   │   ├── types.ts              # Frontend response models
│   │   └── App.tsx               # Application sections and state loading
│   ├── package.json              # Scripts and JavaScript dependencies
│   └── .env.example              # Frontend API URL example
├── data/                         # Local runtime data; ignored by Git
├── .env.example                  # Backend configuration example
├── requirements.txt              # Python dependencies
├── pytest.ini                    # pytest paths and integration marker
└── .gitignore                    # Secrets, generated data, caches, and builds
```

Uploaded PDFs, SQLite files, saved evaluation reports, and generated indexes are
runtime artifacts under `data/` and are excluded from version control.

## Prerequisites

- Git.
- Python 3.10 or newer. The repository does not pin a Python minor version.
- Node.js and npm suitable for the Vite toolchain; use a current Node.js LTS release.
- A Google Gemini API key for live answer generation.
- Network access on the first semantic-retrieval run if the MiniLM model is not cached.

## Quick start

### Clone

```powershell
git clone <repository-url>
cd RAGScope
```

The repository URL is intentionally left as a placeholder because it is not
declared in the project files.

### Backend

#### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m uvicorn backend.app.main:app --reload --port 8000
```

#### macOS/Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m uvicorn backend.app.main:app --reload --port 8000
```

The backend is available at <http://localhost:8000>. When running from the
`backend` directory with `PYTHONPATH=backend`, `app.main:app` is equivalent.

### Frontend

In a second terminal:

```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```

The frontend is available at <http://localhost:5173>. `VITE_API_BASE_URL` should
point to the backend, normally `http://localhost:8000`.

## Configuration

### Backend variables

| Variable | Purpose | Required | Default |
| --- | --- | --- | --- |
| `APP_NAME` | Service name | No | `RAGScope` |
| `APP_ENV` | Environment mode | No | `development` |
| `LOG_LEVEL` | Python logging level | No | `INFO` |
| `FRONTEND_ORIGINS` | Comma-separated allowed browser origins | Production | Localhost origins in development |
| `DATA_DIR` | Runtime data directory | No | `<project>/data` |
| `DATABASE_PATH` | SQLite path override | No | `$DATA_DIR/ragscope.sqlite3` |
| `MAX_UPLOAD_BYTES` | Maximum PDF upload size | No | `26214400` (25 MiB) |
| `PORT` | Backend port | No | `8000` |
| `GEMINI_API_KEY` | Google GenAI credential | Production/live generation | None |
| `GOOGLE_API_KEY` | Legacy credential name | No | None |
| `GOOGLE_GENAI_MODEL` | Gemini model name | No | `gemini-3.5-flash` |
| `JWT_SECRET_KEY` | Signing key for access tokens | Yes | None; production startup rejects missing or placeholder values |
| `JWT_ALGORITHM` | JWT signing algorithm | No | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access-token lifetime | No | `30` |
| `AUTH_RATE_LIMIT` | Login/registration attempts per process window and client | No | `5` |
| `AUTH_RATE_WINDOW_SECONDS` | Authentication rate-limit window | No | `300` |
| `MAX_QUESTION_LENGTH` | Maximum QA question length | No | `4000` |

`GEMINI_API_KEY` and the legacy `GOOGLE_API_KEY` map to the same setting;
`GEMINI_API_KEY` takes precedence. Production mode also requires explicit
`FRONTEND_ORIGINS`.

```dotenv
APP_ENV=development
LOG_LEVEL=INFO
FRONTEND_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
DATA_DIR=./data
MAX_UPLOAD_BYTES=26214400
PORT=8000
GEMINI_API_KEY=your_gemini_api_key
GOOGLE_GENAI_MODEL=gemini-3.5-flash
JWT_SECRET_KEY=replace-with-a-random-secret-at-least-32-characters
AUTH_RATE_LIMIT=5
AUTH_RATE_WINDOW_SECONDS=300
MAX_QUESTION_LENGTH=4000
```

### Frontend variables

| Variable | Purpose | Required | Default |
| --- | --- | --- | --- |
| `VITE_API_BASE_URL` | Public HTTP(S) URL of the backend | Development: no; production: yes | `http://localhost:8000` in development |

Never put Gemini credentials in frontend environment files. Keep `.env` files
local; `.gitignore` excludes secrets and generated runtime data.

## Running the application

Run the backend and frontend in separate terminals as shown above, then:

- Open the UI at <http://localhost:5173>.
- Check liveness with `GET http://localhost:8000/health`.
- Check startup, database, retrieval, and generation readiness with
  `GET http://localhost:8000/ready`.
- Open FastAPI's generated documentation at
  <http://localhost:8000/docs> or the OpenAPI schema at
  <http://localhost:8000/openapi.json>.

Common setup failures include an unset backend API key, a frontend
`VITE_API_BASE_URL` pointing to the wrong port, missing CORS origins in production,
and a first-run MiniLM download being blocked by the network.

## API reference

FastAPI validates request and response models and exposes interactive Swagger
documentation at `/docs`.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/` | Service name and description |
| `GET` | `/health` | Lightweight liveness check |
| `GET` | `/ready` | Startup, database, retrieval, and generation readiness; returns `503` when unavailable |
| `POST` | `/documents/upload` | Upload and index one PDF as multipart field `file` |
| `GET` | `/documents` | List documents, newest first |
| `GET` | `/documents/{document_id}` | Get document metadata |
| `GET` | `/documents/{document_id}/status` | Get processing status and counts |
| `DELETE` | `/documents/{document_id}` | Delete a document and rebuild indexes |
| `POST` | `/indexes/rebuild` | Rebuild dense and BM25 indexes |
| `GET` | `/indexes/status` | Report index readiness and active generation |
| `POST` | `/qa` | Retrieve evidence and generate a cited answer |
| `GET` | `/evaluation/metrics` | Load saved numeric evaluation metrics |

### Upload a PDF

```bash
curl -X POST http://localhost:8000/documents/upload \
  -F "file=@./document.pdf"
```

Successful responses contain `document_id`, `filename`, `status`, `page_count`,
and `chunk_count`. Uploads that are not PDFs, exceed `MAX_UPLOAD_BYTES`, have an
invalid PDF signature, or contain no extractable text are rejected.

### Ask a question

Request:

```json
{
  "question": "What testing strategy is described?",
  "top_k": 5
}
```

`top_k` defaults to 5 and must be between 1 and 50. A successful response has this
shape:

```json
{
  "answer": "The document recommends ... [S1]",
  "citations": ["S1"],
  "sources": [
    {
      "source_id": "S1",
      "document_id": "document-1234abcd",
      "filename": "document.pdf",
      "page_number": 4,
      "chunk_id": "document-1234abcd-p4-c0",
      "text": "Retrieved passage text...",
      "score": 0.031,
      "semantic_rank": 1,
      "bm25_rank": 2,
      "semantic_score": 0.78,
      "bm25_score": 3.1
    }
  ]
}
```

The exact numeric scores depend on the indexed corpus. Retrieval failures, missing
evidence, unavailable generation credentials, and invalid generated citations are
reported as API errors rather than silently returning an unsupported answer.

### Document and index responses

Document responses include status, page/chunk counts, byte size, timestamps, and
an error field when applicable. Index status includes `dense_status`,
`bm25_status`, `active_generation_id`, persisted/indexed chunk counts, and whether
an index operation is in progress. Evaluation responses contain `available`,
`message`, and a numeric `metrics` object.

## Retrieval pipeline

1. **Encoding:** chunks and queries use the same lazy
   `sentence-transformers/all-MiniLM-L6-v2` encoder. Vectors are L2-normalized.
2. **Dense search:** FAISS `IndexFlatIP` compares normalized vectors using inner
   product, equivalent to cosine similarity for these vectors.
3. **Lexical search:** BM25Okapi scores lowercase Unicode word tokens.
4. **Fusion:** the top results from both paths are merged with RRF using
   `1 / (k + rank)` and a default `k=60`.
5. **Context:** fused chunks retain filename, page, chunk ID, and component scores.
6. **Generation:** the selected context is placed in a grounded Gemini prompt.

The two retrieval paths complement one another: semantic search can match related
wording, while BM25 can preserve exact names, terms, and identifiers. RAGScope does
not publish retrieval-quality or latency benchmarks.

## Citation and evidence

The backend assigns `S1`, `S2`, and later IDs to sources in each individual QA
context. These IDs are response-local and should not be treated as permanent
document identifiers. The response also includes:

- `document_id`: stable identifier for the uploaded document record.
- `filename`: original uploaded filename.
- `page_number`: 1-based source page.
- `chunk_id`: deterministic document/page/chunk identifier.
- `text`: the retrieved passage.
- `score`, `semantic_rank`, `bm25_rank`, and component scores when available.

The generation prompt requires factual claims to cite bracketed source IDs. The
backend rejects unknown source IDs and rejects answers with no citation unless the
answer clearly states that there is insufficient evidence. In the frontend,
valid citation tokens are buttons; selecting one focuses the matching source card
and exposes the passage, page, chunk, and retrieval scores.

## Evaluation

`GET /evaluation/metrics` reads `data/evaluation/metrics.json` when the file is
present. The API accepts either a top-level numeric object or an object containing
`{"metrics": {...}}`, and rejects non-numeric metric values. The frontend displays
the saved values in its Evaluation view.

The repository does not include a tracked evaluator, benchmark dataset, metric
definitions, or automatic evaluation command. Therefore, no benchmark score or
metric interpretation is claimed here; the current endpoint is a display and
validation surface for an externally produced saved report.

## Authentication

RAGScope uses short-lived JWT access tokens with Argon2 password hashing. Register
with `POST /api/auth/register`, log in with `POST /api/auth/login`, and query
`GET /api/auth/me` with a bearer token. Document, index, QA, and metrics endpoints
require authentication. Tokens are held in frontend memory and are not written to
browser storage.

Documents are owned by the registering user. Legacy documents without an owner
remain inaccessible until an explicit administrative assignment process is added.
Retrieval rebuilds a hybrid FAISS/BM25 scope from only the authenticated user's
active chunks before ranking, so another user's chunks cannot enter the generation
context.

## Persistence

| Data | Location | Behavior |
| --- | --- | --- |
| Uploaded PDFs | `$DATA_DIR/documents/` | Stored on disk after validation |
| Documents and chunks | SQLite (`$DATABASE_PATH`) | Metadata, status, SHA-256, page/chunk counts, and text survive restarts |
| Dense indexes | `$DATA_DIR/indexes/users/<user-id>/generations/` | FAISS files and owner-scoped manifests are saved as validated generations |
| BM25 index | In memory per user | Reconstructed only from that user's active chunks during restore |
| Evaluation report | `$DATA_DIR/evaluation/metrics.json` | Read when present; not generated by the API |

SQLite enables foreign keys, WAL journaling, and a five-second busy timeout. At
startup, the application validates stored PDFs and each user's active index
manifest. A missing or invalid generation is rebuilt from that user's active
chunks without loading another user's FAISS or BM25 data. Index writes use a
staging directory and atomic replacement; operations for the same user are
serialized by a per-user lock, while independent users can index concurrently.

## Testing

Run backend tests from the repository root:

```powershell
python -m pytest
python -m ruff check .
```

The backend suite covers configuration, API contracts, document management,
ingestion, persistence and recovery, dense retrieval, BM25/RRF hybrid retrieval,
index persistence, and generation/citation validation. The integration-marked
retrieval test uses the real MiniLM model and may download model weights.

Run frontend checks:

```powershell
cd frontend
npm test
npm run lint
npm run build
```

Frontend tests use Vitest, jsdom, and Testing Library and cover API behavior,
application sections, document management, evaluation display, Markdown/citation
rendering, and source cards.

## Security considerations

- Keep `GEMINI_API_KEY` in backend-only environment configuration; never commit it
  or expose it through `VITE_*` variables.
- Upload handling restricts the extension, checks the `%PDF` signature, enforces
  `MAX_UPLOAD_BYTES`, stages files before replacement, and validates stored-file
  integrity with SHA-256.
- Stored paths are checked to remain inside the configured data directory.
- Development CORS defaults are limited to localhost origins; production requires
  explicit `FRONTEND_ORIGINS`, a configured generation credential, and a
  non-placeholder `JWT_SECRET_KEY`. JWT algorithms are pinned to HS256 and
  required `sub`, `iat`, and `exp` claims are verified.
- Login and registration use a process-local rate limiter keyed by the direct
  client address. It returns HTTP 429 after the configured threshold. Deployments
  with multiple workers or replicas must place a shared limiter at the reverse
  proxy or API gateway; forwarded IP headers are not trusted by this application.
- API responses include anti-clickjacking, MIME-sniffing, referrer, and restrictive
  Content-Security-Policy headers. Production HTTPS and TLS termination remain
  deployment responsibilities.
- SQLite backups must use SQLite's online backup API or a coordinated backup while
  WAL is handled, and must include the database plus `$DATA_DIR/documents` and
  `$DATA_DIR/indexes`. Restore the database and PDFs first, then start RAGScope so
  validated per-user indexes can be rebuilt; never overwrite a live data directory
  without a separate recovery copy.
- The saved evaluation report is treated as an application-wide, non-tenant
  artifact. Do not place user, document, query, or source-level data in
  `data/evaluation/metrics.json`; tenant-specific evaluation results must be
  stored and exposed through an owner-scoped design before being enabled.
- Local documents, databases, indexes, evaluation output, virtual environments,
  dependencies, and build artifacts are ignored by Git.
- Rate limiting is process-local and is not a substitute for distributed abuse
  protection. The repository does not provide TLS termination or a production
  deployment configuration.

## Limitations and roadmap

### Current limitations

- PDF is the only supported upload format.
- Text extraction depends on extractable PDF text; scanned-image OCR is not
  implemented.
- Gemini credentials are required for live answers.
- Evaluation is limited to loading a saved numeric JSON report.
- BM25 is reconstructed in memory rather than stored as a separate serialized
  artifact.
- Legacy ownerless documents remain inaccessible until explicitly assigned.
- No production deployment manifests or performance benchmarks are included.

### Planned directions

These are potential improvements, not completed features:

- Add OCR and additional document formats.
- Add a first-class evaluation runner and benchmark dataset.
- Improve document lifecycle and retention controls.
- Add authentication, authorization, and production deployment guidance.
- Expand observability and operational metrics.

## Contributing

1. Fork the repository.
2. Create a focused feature branch.
3. Make the smallest change that addresses the issue.
4. Run the backend and frontend checks in [Testing](#testing).
5. Open a pull request describing the behavior change and validation performed.

Please avoid committing `.env` files, uploaded documents, databases, generated
indexes, model caches, or build outputs.

## License and acknowledgements

No project license file is currently tracked, so RAGScope should not be assumed to
be released under a particular open-source license. Add a `LICENSE` file before
redistributing it under defined terms.

RAGScope builds on:

- FastAPI and Uvicorn
- React, TypeScript, Vite, Tailwind CSS, and Vitest
- PyMuPDF
- Sentence Transformers and NumPy
- FAISS
- `rank-bm25`
- Google GenAI
- SQLite
