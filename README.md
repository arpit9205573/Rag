# Papertrail — private document chat

React + FastAPI application for uploading documents and asking grounded,
cited questions. Neon/PostgreSQL stores accounts and conversations, Qdrant
stores embeddings, and Neo4j can store explicit cross-document references.

## What is included

- The active application lives in `backend/` and `frontend/`. The original
  prototype and its sample files under `app/` are retained but are not used by
  the new application.
- Email/password registration and bearer-token authentication.
- User-scoped document records, files, vector search, and conversations.
- PDF, DOCX, PPTX, XLSX, CSV, TXT, and Markdown text ingestion.
- Multiple selected documents per conversation; recent turns are included for
  follow-up questions.
- Answers include expandable source excerpts with page, slide, sheet, or section
  references.
- Optional Neo4j links when one of a user's documents names another document.
  Mentioned documents are shown as cross-references in the context panel and can
  be added to the active chat.

## Credentials and local setup

Real credentials belong in the ignored root `.env`; do not commit it or put
provider secrets in React/Vite variables. The `.env` file already exists in
this workspace; update it locally and do not replace it.

Set these values in `.env`:

| Variable | Obtain it from |
| --- | --- |
| `DATABASE_URL` | Neon project dashboard → Connect → connection string (use pooled or direct PostgreSQL URL with SSL) |
| `JWT_SECRET_KEY` | Generate a private random secret, e.g. `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `COHERE_API_KEY` | Cohere dashboard → API keys |
| `QDRANT_URL`, `QDRANT_API_KEY` | Qdrant Cloud cluster → connection details |
| `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE` | Neo4j Aura instance → connection details; optional |

The root `.env` already exists locally and is Git-ignored. Keep its values
private and update it without replacing the file; `.env.example` contains only
placeholders. Neo4j is optional; the application can run without graph links.
For a Cohere API key and a Qdrant cluster, their service usage may incur cost.

The Neon connection must use the exact key `DATABASE_URL` in `.env`. Keep all
credential values private.

## Run locally on Windows

Open PowerShell at the repository root and create the Python environment:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
Set-Location backend
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

The backend reads credentials from the project-root `.env` and creates the
initial PostgreSQL tables at startup. API docs are at `http://localhost:8001/docs`;
health is at `http://localhost:8001/health`.

In another PowerShell window, start the frontend:

```powershell
Set-Location C:\Users\Arpit\project\frontend
npm install
$env:VITE_API_URL = "http://localhost:8001/api"
npm run dev
```

Open the Vite URL (normally `http://localhost:5173`). Uploaded originals are
stored in the local `storage/` directory. The backend uses pure-Python
PostgreSQL and Qdrant clients and `pdfplumber` for PDF extraction to avoid
native database/vector/PDF DLL dependencies on Windows. The default CORS list
allows both `localhost:5173` and `127.0.0.1:5173`.

## Security notes

All document API operations require a signed-in user. Document ownership is
checked in PostgreSQL, and every vector query/deletion includes both user ID
and document ID filters. The browser stores only the short-lived bearer token;
provider credentials stay on the backend. Serve the application behind HTTPS,
use a strong unique JWT secret, and restrict `CORS_ORIGINS` before deployment.
This scaffold does not implement email verification, password recovery, rate
limits, malware scanning, or OCR for scanned PDFs; add those before production.
