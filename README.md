# JobHunt AI

A **Multi-Profile, 5-Agent + Hybrid RAG** agentic job-hunting system powered by **Google Gemini** (`gemini-2.5-flash`, `gemini-2.5-pro`, `gemini-embedding-001`), **LangGraph**, **FastAPI**, **ChromaDB + BM25**, and a stage-by-stage **React + Vite + Tailwind** dashboard.

> **New to the codebase?** Read the full technical deep-dive in **[ARCHITECTURE.md](ARCHITECTURE.md)** (diagrams, Hybrid RAG math, all 5 agents, 46-column CSV schema, API reference, safety guardrails, and extension guide).

## Architecture Overview

```text
Stage 0: Resume Upload (+ Optional Brag/Project Notes) -> Hybrid RAG (candidate_knowledge)
   ↓
Agent 1: Job Discovery (All UK Job Types) -> data/jobs.csv + RAG (job_descriptions)
   ↓
Agent 2: Gap Analysis -> Per-job .md & .docx reports + RAG (gap_history)
   ↓
Agent 3: ATS Resume Tailoring + Claim Verification -> Per-job .docx & .pdf
   ↓
Agent 4: Form Detection, Prefill & Cover Note Drafts (NO submit) -> prefill.json + screenshot
   ↓
[Human-in-the-Loop Approval Gate in Stage 4 UI + Windows Laptop Toast + Bell Alert]
   ↓  (Only after you check the agreement box & click Approve & Proceed to Agent 5)
Agent 5: Apply Action & Atomic CSV Finalizer -> Updates jobs.csv (applied_flag = YES)
```

---

## Local Storage & Databases (Zero External DB Setup Required)

Yes — JobHunt AI uses **100% local, embedded storage** inside the `data/` folder (no Docker, PostgreSQL server, or cloud database needed):

| Store | Path | Purpose |
| :--- | :--- | :--- |
| **SQLite Database** | `data/app_state.db` | Candidate profile, pipeline run history, live logs, in-UI notification bell history, approval audit log, and indexed knowledge doc metadata. |
| **ChromaDB (Vector DB)** | `data/chroma_db/` | Embedded persistent local vector store holding 4 Hybrid RAG collections: `candidate_knowledge`, `job_descriptions`, `qa_memory`, and `gap_history` (falls back gracefully to a local JSON cosine vector store if ChromaDB isn't available). |
| **Master CSV Tracker** | `data/profiles/<profile_id>/jobs.csv` | Single source of truth per candidate profile for all discovered UK jobs (all job types), ATS scores, report/resume/prefill paths, approval flags, and `applied_flag`. |
| **Rolling CSV Backups** | `data/profiles/<profile_id>/backups/` | Automatic timestamped snapshots before every atomic `jobs.csv` write. |
| **Generated Files** | `data/profiles/<profile_id>/{uploads,gap_reports,tailored_resumes,prefills}/` | Uploaded resumes, Agent 2 `.md`/`.docx` reports, Agent 3 single clean PDF (`<Name>_<Company>.pdf` with natural pagination, internal diff JSON hidden in `.meta/`, DOCX built on download), and Agent 4 prefill JSON + preview screenshots. |

*(Multi-profile isolation: create separate candidate profiles anytime using the **Active Profile** switcher at the top of the left sidebar — each person gets completely isolated folders, `jobs.csv`, notifications, audit logs, and RAG vectors with zero leakage.)*

*(Optional future upgrade: `backend/app/rag/store.py` uses a clean adapter so ChromaDB can be swapped for PostgreSQL `pgvector` later if desired.)*

---

## Step-by-Step Guide to Start the Project (Windows)

### Step 1 — Go to the project folder and create `.env`
```powershell
cd C:\AI-Projects\jobhunt-ai
Copy-Item .env.example .env
```
*(Note: `.env` is optional for your first demo test — offline heuristic parsing + realistic sample UK jobs work immediately without API keys.)*

### Step 2 — Set up the Python backend virtual environment
*(CPython 3.12 is recommended. The `.venv` folder is already created if you see it in the project root.)*
```powershell
cd C:\AI-Projects\jobhunt-ai
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -r backend\requirements.txt
```
Optional — install Playwright Chromium for live ATS form previews & assisted prefill:
```powershell
.\.venv\Scripts\python.exe -m playwright install chromium
```

### Step 3 — Install frontend dependencies
```powershell
cd C:\AI-Projects\jobhunt-ai\frontend
npm install
```

### Step 4 — Add your API keys to `.env` (Recommended for live mode)
Open `C:\AI-Projects\jobhunt-ai\.env` and fill in:
* `GEMINI_API_KEY` — Google AI Studio key for Gemini Flash (`gemini-2.5-flash`), Pro (`gemini-2.5-pro`), and Embeddings (`gemini-embedding-001`)
* `ADZUNA_APP_ID` / `ADZUNA_APP_KEY` — free UK key from Adzuna Developer Portal
* `REED_API_KEY` — free UK key from Reed.co.uk Developers
* `PUBLIC_ATS_BOARDS` — optional comma-separated `provider:slug` (e.g., `greenhouse:monzo,lever:deliveroo`)
* **Notifications:** Windows laptop desktop toast + in-UI Notification Bell are **enabled by default** with zero setup! SMTP Email and Telegram are optional backups.

### Step 5 — Start both Backend & Frontend

**Option A — One-command launcher:**
```powershell
cd C:\AI-Projects\jobhunt-ai
.\scripts\start_all.ps1
```

**Option B — Manual (two PowerShell windows):**
* **Terminal 1 (FastAPI Backend):**
  ```powershell
  cd C:\AI-Projects\jobhunt-ai\backend
  ..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
  ```
* **Terminal 2 (React Frontend):**
  ```powershell
  cd C:\AI-Projects\jobhunt-ai\frontend
  npm run dev
  ```

### Step 6 — Open the app & run your first workflow
1. Open **`http://localhost:5173`** in your browser *(API docs: `http://localhost:8000/docs`)*.
2. Go to **Stage 0 · Resume & RAG** and upload your PDF or DOCX resume.
3. Click **Run Pipeline** (top right) to run **Agents 1 → 2 → 3 → 4**.
4. When Agent 4 finishes, you'll receive a **Windows desktop toast** + **Notification Bell alert**.
5. Open **Stage 4 · Prefill & Approve**, review/edit prefilled fields, check the **Human-in-the-Loop Agreement** box, and click **Approve & Proceed to Agent 5** to apply and update `data/jobs.csv`.

---

## Scheduling (Every 2 Hours, 08:00–18:00 UK Time)
* Built-in **APScheduler** runs automatically inside the FastAPI backend at `08:00, 10:00, 12:00, 14:00, 16:00, 18:00` (`Europe/London`). Toggle it anytime in **Schedule & Settings**.
* Optional Windows Task Scheduler trigger: run `.\scripts\register_task_scheduler.ps1` (backend must be running).

## Key Safety Guardrails
* **No resume fabrication:** Agent 3 cites verified RAG `chunk_id`s and runs a numeric claim-verification check against your uploaded resume.
* **No CAPTCHA / anti-bot bypass:** Agent 4 & Agent 5 stop immediately and prompt you to complete any login or verification manually.
* **Mandatory Human-in-the-Loop Gate:** Agent 5 refuses to run until `approved_by_user == YES` via Stage 4's interactive agreement button.
* **PII masking:** Optionally redacts name, email, and phone before sending resume text to Gemini APIs.
* **Atomic CSV tracking:** `data/jobs.csv` uses cross-process file locking, atomic replace, and rolling snapshots in `data/backups/`.

## Running Tests
```powershell
cd C:\AI-Projects\jobhunt-ai
.\.venv\Scripts\python.exe -m pytest backend\tests -v
```

## Troubleshooting
* **`tsc` or `vite` is not recognized:** Run `npm install` inside `C:\AI-Projects\jobhunt-ai\frontend` first.
* **Windows toast not appearing:** Check Windows Settings → System → Notifications and click **Send Test Windows Notification** in **Schedule & Settings**.
* **FastAPI import error:** Always launch uvicorn using `C:\AI-Projects\jobhunt-ai\.venv\Scripts\python.exe` (CPython 3.12), not a global Python install.
