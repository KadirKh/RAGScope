## RAGScope

RAGScope is a FastAPI backend and React frontend for grounded document question answering.

### Backend

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONPATH = "backend"
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

From the repository root, the equivalent package-qualified command is:

```powershell
python -m uvicorn backend.app.main:app --reload --port 8000
```

The backend exposes:

- `POST /documents/upload` for PDF ingestion and indexing
- `GET /documents/{document_id}/status` for processing status
- `POST /qa` for grounded answers with source citations
- `GET /evaluation/metrics` for saved metrics, or an explicit unavailable response

Set `GEMINI_API_KEY` and `GOOGLE_GENAI_MODEL` in a local `.env` file for live answers.
The backend also accepts the legacy `GOOGLE_API_KEY` variable for compatibility, but
`GEMINI_API_KEY` takes precedence when both are set.

### Frontend

```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```

The frontend reads `VITE_API_BASE_URL` from `frontend/.env` and defaults to no embedded API credentials. The Vite development server runs at `http://localhost:5173`.

For a production build:

```powershell
npm run build
```