# JobHunt AI — Complete Architecture & Technical Deep Dive

Welcome! This document explains **everything** about **JobHunt AI** from first principles — how the system is organized, how every agent works, how Hybrid RAG grounds AI outputs, how data flows across CSV/SQLite/ChromaDB, how the React UI stays in sync in real time, and how to extend or debug any module.

It is written so that **any newcomer** (junior engineer, collaborator, or interviewer) can understand the full codebase without reading every file first.

---

## Table of Contents

1. [What JobHunt AI Solves (Big Picture)](#1-what-jobhunt-ai-solves-big-picture)
2. [High-Level System Architecture](#2-high-level-system-architecture)
3. [Complete Repository Map](#3-complete-repository-map)
4. [End-to-End Request & Pipeline Lifecycle](#4-end-to-end-request--pipeline-lifecycle)
5. [Core Layer: Config, Data Models & Gemini LLM Client](#5-core-layer-config-data-models--gemini-llm-client)
6. [Hybrid RAG Layer (Chunking, ChromaDB, BM25 & RRF)](#6-hybrid-rag-layer-chunking-chromadb-bm25--rrf)
7. [Deep Dive: All 5 Agents & LangGraph Orchestration](#7-deep-dive-all-5-agents--langgraph-orchestration)
8. [Document Generation Layer (DOCX & PDF)](#8-document-generation-layer-docx--pdf)
9. [Storage & Local Databases](#9-storage--local-databases)
10. [Real-Time Events, Notifications & Scheduler](#10-real-time-events-notifications--scheduler)
11. [FastAPI Backend & Complete API Reference](#11-fastapi-backend--complete-api-reference)
12. [Frontend Architecture (React + Vite + Tailwind)](#12-frontend-architecture-react--vite--tailwind)
13. [Safety, Truthfulness & Compliance Guardrails](#13-safety-truthfulness--compliance-guardrails)
14. [Demo/Offline Mode vs. Live Production Mode](#14-demooffline-mode-vs-live-production-mode)
15. [Testing Strategy](#15-testing-strategy)
16. [How to Extend the Project](#16-how-to-extend-the-project)
17. [Glossary of Key Concepts](#17-glossary-of-key-concepts)

---

## 1. What JobHunt AI Solves (Big Picture)

Applying for tech roles manually involves repeating the same slow steps for every job:
1. Checking multiple job boards across permanent, part-time, contract, and fixed-term listings.
2. Reading each job description (JD) and figuring out which skills match or are missing.
3. Tailoring a resume per role so Applicant Tracking Systems (ATS) and recruiters see relevant experience immediately.
4. Filling out repetitive application forms and writing cover notes.
5. Tracking which jobs you actually applied to so you never double-apply or lose track.

**JobHunt AI automates steps 1–4 with specialized AI agents + Hybrid RAG, pauses at an explicit Human-in-the-Loop (HITL) approval gate, and only runs step 5 after you explicitly agree and click Approve.**

### Key Design Goals
* **Multi-profile isolation:** Manage 1 or multiple candidates independently on the same laptop via the **Active Profile** switcher — each profile has its own `data/profiles/<profile_id>/` folder, `jobs.csv`, SQLite rows, and `profile_id`-scoped RAG vectors.
* **Resume-agnostic:** Works with *any* uploaded PDF, DOCX, TXT, or Markdown resume (with automatic PDF ligature normalization so `fi`/`fl`/`ffi` never render as black squares).
* **Single clean PDF per job:** Saves `<Candidate>_<Company>.pdf` with natural pagination (`Page X of Y` footer, hidden `.meta/*.json` for UI diff, DOCX generated on demand on download).
* **Zero fabrication:** AI may re-order, emphasize, and tighten genuine experience — it preserves all real employers, dates, bullets, and education and is prevented from inventing metrics or missing skills.
* **Policy-safe:** Never bypasses CAPTCHAs, login walls, or anti-bot checks; never submits an application without human sign-off.
* **Local-first:** Uses embedded local storage (`SQLite`, `ChromaDB`, and per-profile `jobs.csv`). No Docker or cloud database is required.
* **Graceful degradation:** Every external integration (Gemini API, Adzuna, Reed, Playwright, ChromaDB) has a clean deterministic/local fallback so you can test the entire app offline before adding API keys.

---

## 2. High-Level System Architecture

```mermaid
flowchart TD
    USER["User (Browser + Windows Laptop)"] --> UI["React + Vite + Tailwind UI (localhost:5173)"]
    UI <-->|"REST JSON + SSE Live Stream"| API["FastAPI Server (localhost:8000)"]

    API --> RT["AppRuntime (runtime.py)\nShared Services, Lock & Event Bus"]
    SCHED["APScheduler\nEvery 2h: 08,10,12,14,16,18 Europe/London"] --> RT

    RT --> GRAPH["LangGraph 5-Agent State Machine (graph.py)"]

    subgraph PREP["Automated Preparation Pipeline (Agents 1-4)"]
        S0["Stage 0: Resume Parser\n(resume_parser.py)"] --> RAG
        A1["Agent 1: Job Discovery\n(agent1_discovery.py)"] --> CSV["data/jobs.csv\n(Master Tracker)"]
        A1 -->|"Index JD Chunks"| RAG
        CSV --> A2["Agent 2: Gap Analysis\n(agent2_gap.py)"]
        A2 --> GAPS["data/gap_reports/\n.md + .docx per job"]
        A2 -->|"Index Gap Trends"| RAG
        GAPS --> A3["Agent 3: ATS Resume Tailoring\n(agent3_tailor.py)"]
        A3 --> RES["data/tailored_resumes/\n.docx + .pdf + .json diff"]
        RES --> A4["Agent 4: Form Prefill (NO Submit)\n(agent4_prefill.py)"]
        A4 --> PRE["data/prefills/\n_prefill.json + _preview.png"]
    end

    PRE --> GATE{"Human-in-the-Loop Gate\n(Stage 4 UI + Windows Toast)"}
    GATE -->|"Save Approved Q&A"| RAG
    GATE -->|"Skip / Edit"| CSV
    GATE -->|"Check Agreement + Approve"| A5["Agent 5: Apply & CSV Finalizer\n(agent5_apply.py)"]

    A5 -->|"Playwright / SMTP Email / Manual Pack"| PORTALS["UK Job Portals & Email"]
    A5 -->|"Atomic Write: applied_flag = YES"| CSV

    RAG["Hybrid RAG Service\nChromaDB + BM25 + RRF"] -.-> A2
    RAG -.-> A3
    RAG -.-> A4

    LLM["GeminiClient (llm/client.py)\nFlash + Pro + Embedding + PII Masker"] -.-> S0
    LLM -.-> RAG
    LLM -.-> A2
    LLM -.-> A3
    LLM -.-> A4

    RT --> DB["SQLite (data/app_state.db)\nProfile, Runs, Logs, Notifications, Audit"]
    RT --> NOTIF["NotificationService\nWindows Toast + In-UI Bell + SSE"]
    NOTIF --> USER
```

### Separation of Responsibilities (Why It Is Structured This Way)
* **Backend (`backend/app/`)**: Pure Python service layer. Orchestration, AI calls, RAG indexing, file generation, CSV locking, scheduling, and notifications live here.
* **Agents (`backend/app/agents/`)**: Each agent has a single responsibility and communicates through well-defined Pydantic schemas and `data/jobs.csv` state transitions.
* **Storage (`backend/app/storage/`)**: Keeps the user-visible master spreadsheet (`jobs.csv`) separate from operational metadata (`app_state.db`).
* **Frontend (`frontend/src/`)**: Thin, reactive dashboard driven by REST calls + Server-Sent Events (SSE) for real-time progress.

---

## 3. Complete Repository Map

```text
C:\AI-Projects\jobhunt-ai\
├── .env                              # Your local secrets (gitignored)
├── .env.example                      # Template showing every supported setting
├── .gitignore                        # Excludes .env, .venv, node_modules, runtime data
├── README.md                         # Quick-start guide & troubleshooting
├── ARCHITECTURE.md                   # This deep-dive technical reference
├── start_all.bat                     # Double-click / CMD launcher for Windows
├── scripts\
│   ├── start_all.ps1                 # Opens backend (8000) & frontend (5173) windows
│   └── register_task_scheduler.ps1   # Optional Windows Task Scheduler 2-hour trigger
│
├── backend\
│   ├── requirements.txt              # Python 3.12 dependencies
│   ├── tests\
│   │   └── test_pipeline.py          # Automated unit + end-to-end HITL tests
│   └── app\
│       ├── config.py                 # Pydantic Settings + paths + schedule parsing
│       ├── models.py                 # All Pydantic schemas + CSV_COLUMNS contract
│       ├── runtime.py                # Shared singleton container, SSE bus & APScheduler
│       ├── notifications.py          # Windows toast + SQLite/SSE bell + optional Email/TG
│       ├── main.py                   # FastAPI routes + SSE endpoint + SPA static server
│       │
│       ├── llm\
│       │   └── client.py             # GeminiClient (Flash/Pro/Embed), retries, PII Masker
│       │
│       ├── rag\
│       │   ├── chunker.py            # Semantic chunkers for Resume, JD, Q&A, Gap History
│       │   ├── store.py              # ChromaDB PersistentClient + JSON cosine fallback
│       │   ├── bm25_index.py         # Sparse BM25 keyword search (exact acronyms/tools)
│       │   └── retriever.py          # Hybrid search + Reciprocal Rank Fusion (RRF)
│       │
│       ├── storage\
│       │   ├── csv_store.py          # Atomic, file-locked jobs.csv + rolling backups
│       │   └── sqlite_store.py       # SQLite state: profile, runs, logs, alerts, audit
│       │
│       ├── docs\
│       │   ├── gap_renderer.py       # Builds Agent 2 reports (.md and .docx)
│       │   └── resume_renderer.py    # Builds ATS-safe single-column .docx and .pdf
│       │
│       └── agents\
│           ├── resume_parser.py      # PDF/DOCX/TXT/MD extractor -> CandidateProfile
│           ├── graph.py              # LangGraph StateGraph (Agents 1 -> 2 -> 3 -> 4)
│           ├── agent1_discovery.py   # Multi-source UK job fetch, scoring & CSV upsert
│           ├── agent2_gap.py         # RAG-grounded gap analysis -> .md & .docx
│           ├── agent3_tailor.py      # Citation-grounded tailoring + claim verification
│           ├── agent4_prefill.py     # Portal inspection, prefill JSON, screenshot (NO submit)
│           ├── agent5_apply.py       # Post-approval submission + atomic CSV finalizer
│           └── sources\
│               ├── job_normalizer.py # Normalizes job_type, schedule, work_mode, portal
│               ├── adzuna.py         # Adzuna UK API client
│               ├── reed.py           # Reed.co.uk API client
│               ├── ats_public.py     # Public Greenhouse / Lever / Ashby JSON feeds
│               └── mock_uk.py        # Sample UK roles covering all job types (offline demo)
│
├── frontend\
│   ├── package.json                  # React 18, Vite 5, Tailwind CSS 3, lucide-react
│   ├── vite.config.ts                # Dev server on 5173, proxies /api -> localhost:8000
│   └── src\
│       ├── main.tsx                  # React DOM entry point
│       ├── index.css                 # Tailwind directives & shared button/card styles
│       ├── types.ts                  # TypeScript interfaces mirroring backend models
│       ├── api.ts                    # Typed fetch wrapper for all backend endpoints
│       ├── App.tsx                   # Sidebar, header, SSE subscriber & toast banners
│       ├── components\
│       │   ├── ProfileSwitcher.tsx   # Multi-profile dropdown, + New Profile & Delete
│       │   ├── PipelineStepper.tsx   # Top stage-by-stage live progress bar
│       │   └── NotificationCenter.tsx# Header bell icon, unread badge & dropdown feed
│       └── pages\
│           ├── OverviewPage.tsx      # KPI funnel, job types chart, recurring gaps, logs
│           ├── ProfileRagPage.tsx    # Stage 0: resume upload, defaults & RAG tester
│           ├── JobsPage.tsx          # Stage 1: live filterable jobs.csv table + CSV export
│           ├── GapsPage.tsx          # Stage 2: Markdown gap viewer + DOCX download
│           ├── ResumesPage.tsx       # Stage 3: Before/After diff, integrity check, PDF/DOCX
│           ├── ApprovalPage.tsx      # Stage 4: editable prefill fields + Agree & Apply button
│           ├── AppliedPage.tsx       # Stage 5: applied tracker, Confirm Applied & audit log
│           └── SettingsPage.tsx      # 2h scheduler toggle, test toast & API readiness
│
└── data\                             # Runtime artifacts (gitignored)
    ├── chroma_db\                    # Persistent ChromaDB vector store (profile_id scoped)
    ├── app_state.db                  # SQLite database (profiles table, logs, alerts, audit)
    └── profiles\
        └── <profile_id>\             # Isolated workspace per candidate (e.g. hemi_bhavsar)
            ├── jobs.csv              # Master job spreadsheet for this candidate
            ├── backups\              # Timestamped rolling snapshots of jobs.csv
            ├── uploads\              # Uploaded base resume & extra project/brag notes
            ├── gap_reports\          # Agent 2 outputs (.md + .docx per job)
            ├── tailored_resumes\     # Agent 3 outputs (1 clean <Name>_<Company>.pdf)
            │   └── .meta\            # Hidden JSON sidecars powering Stage 3 UI diff/reader
            └── prefills\             # Agent 4 outputs (_prefill.json + _preview.png)
```

---

## 4. End-to-End Request & Pipeline Lifecycle

Every job moves through a deterministic state machine tracked inside the `status` column of `data/jobs.csv`:

```mermaid
stateDiagram-v2
    [*] --> discovered: Agent 1 inserts unique job
    discovered --> analyzed: Agent 2 writes .md & .docx gap report
    analyzed --> resume_ready: Agent 3 writes .docx, .pdf & .json diff
    resume_ready --> awaiting_approval: Agent 4 writes _prefill.json (NO submit)
    awaiting_approval --> skipped: User clicks Skip in Stage 4 UI
    awaiting_approval --> approved: User checks Agreement & clicks Approve
    approved --> applying: Agent 5 starts execution
    applying --> applied: Submission confirmed (applied_flag = YES)
    applying --> needs_manual_action: CAPTCHA / login / external portal
    needs_manual_action --> applied: User clicks Confirm Applied
    applying --> failed: Error (can retry)
    failed --> applying: User clicks Retry Agent 5
```

### Step-by-Step Sequence Diagram (Including Human Approval)

```mermaid
sequenceDiagram
    actor User
    participant UI as React UI (5173)
    participant API as FastAPI + Runtime (8000)
    participant LG as LangGraph (Agents 1-4)
    participant RAG as Hybrid RAG (Chroma+BM25)
    participant CSV as data/jobs.csv
    participant A5 as Agent 5 (Apply)
    participant OS as Windows Toast

    User->>UI: Upload resume (Stage 0)
    UI->>API: POST /api/profile/upload-resume
    API->>RAG: Semantic chunk & index candidate_knowledge
    API-->>UI: Parsed profile + chunk count

    User->>UI: Click "Run Pipeline" (or 2h scheduler fires)
    UI->>API: POST /api/pipeline/run
    API->>LG: Start background thread (run_lock acquired)
    LG->>CSV: Agent 1 upserts unique jobs (status=discovered)
    LG->>RAG: Agent 1 indexes job_descriptions
    LG->>RAG: Agent 2 retrieves verified resume + JD chunks
    LG->>CSV: Agent 2 writes gap reports (status=analyzed)
    LG->>RAG: Agent 3 retrieves cited chunks
    LG->>CSV: Agent 3 writes ATS DOCX/PDF (status=resume_ready)
    LG->>RAG: Agent 4 retrieves qa_memory + resume highlights
    LG->>CSV: Agent 4 writes _prefill.json (status=awaiting_approval)
    API->>OS: Show 1 batched Windows desktop toast
    API-->>UI: SSE push: notification + counts_updated

    Note over User,UI: Pipeline PAUSES here — nothing is submitted!
    User->>UI: Open Stage 4, review/edit fields, check Agreement box
    UI->>API: POST /api/approval/{job_id}/approve
    API->>RAG: Save confirmed answers into qa_memory (feedback loop)
    API->>CSV: Update approved_by_user=YES, approved_at=...
    API->>A5: Dispatch Agent 5
    A5->>CSV: Atomic update status=applied, applied_flag=YES
    A5-->>UI: Confirmation ref & updated audit log
```

---

## 5. Core Layer: Config, Data Models & Gemini LLM Client

### 5.1 Configuration (`backend/app/config.py`)
* Uses **`pydantic-settings`** (`BaseSettings`) to read `.env` automatically from `PROJECT_ROOT`.
* `PROJECT_ROOT = Path(__file__).resolve().parents[2]` always resolves cleanly to `C:\AI-Projects\jobhunt-ai`.
* Exposes helper properties so modules never inspect raw env strings:
  * `has_gemini_key`, `has_adzuna_keys`, `has_reed_key`, `has_smtp`, `has_telegram`
  * `schedule_hours_list` (parses `"8,10,12,14,16,18"` → `[8, 10, 12, 14, 16, 18]`)
  * `public_ats_list` (parses `"greenhouse:monzo,lever:deliveroo"` → `[("greenhouse", "monzo"), ...]`)
  * `ensure_directories()` creates all `data/*` directories safely on startup.

### 5.2 Data Contracts (`backend/app/models.py`)
All data flowing between agents, LLM prompts, storage, and HTTP endpoints is strictly typed using **Pydantic v2**:
* `JobStatus`, `JobType`, `WorkMode`, `PortalCategory` enums
* `CSV_COLUMNS` — the **exact ordered list of 46 columns** for `data/jobs.csv`
* `CandidateProfile` (plus `ExperienceEntry`, `EducationEntry`)
* `RetrievedChunk` (carries `chunk_id`, `score`, `dense_score`, `bm25_score`)
* `GapAnalysisResult` (structured Agent 2 output with `GapItem[]` and `citations[]`)
* `TailoredResumeContent` (structured Agent 3 output with `TailoredBullet.source_chunk_ids[]`, `integrity_check_passed`, `honest_gaps_not_added`)
* `PrefillPackage` & `PrefillField` (structured Agent 4 form preview with `status = prefilled | needs_user_input | drafted`)
* `ApprovalRequest`, `PipelineRunRequest`, `NotificationItem`, `RagQueryRequest`

### 5.3 Gemini LLM Client & PII Masking (`backend/app/llm/client.py`)
`GeminiClient` wraps the official **`google-genai`** SDK with four production safeguards:

1. **Two-Tier Model Routing (Cost + Quality Balance):**
   * **`tier="flash"`** (`gemini-2.5-flash`): Fast & low-cost — used for resume parsing (`resume_parser.py`) and cover-note drafting (`agent4_prefill.py`).
   * **`tier="pro"`** (`gemini-2.5-pro`): Deeper reasoning — used for gap analysis (`agent2_gap.py`) and ATS resume rewriting (`agent3_tailor.py`).
2. **Native Structured Outputs (`generate_structured`):**
   * Sets `response_mime_type="application/json"` and `response_schema=response_model` so Gemini returns JSON guaranteed to match the Pydantic schema (zero brittle regex JSON scraping).
3. **Reversible PII Masking (`PIIMasker`):**
   * Enabled by default (`PII_MASKING_ENABLED=true`).
   * Before leaving your machine, known names, emails, and phone numbers are swapped with placeholders (`[PII_1]`, `[EMAIL_2]`, `[PHONE_3]`).
   * After Gemini responds, placeholders are cleanly restored locally — so external API calls never see raw contact details while rendered PDFs/DOCX files still contain your real header.
4. **Exponential Backoff & Embedding Cache:**
   * Retries transient API / rate-limit errors with `1.5s → 3s → 6s` delays.
   * Caches embeddings in-memory by `SHA-256(model + text)` to avoid redundant embedding calls.
   * When `GEMINI_API_KEY` is blank or unavailable, `embed_texts()` falls back to `local_hash_embedding()` (a deterministic L2-normalized 384-dim unigram+bigram feature hashing vector) so Hybrid RAG works offline too!

---

## 6. Hybrid RAG Layer (Chunking, ChromaDB, BM25 & RRF)

**RAG (Retrieval-Augmented Generation)** retrieves *only* the most relevant, verified pieces of information for each job instead of dumping everything into every prompt. This improves accuracy, reduces hallucinations, lowers token costs, and enables exact source citations.

### 6.1 Why *Hybrid* Search (Dense + BM25)?
* **Dense vector search** (semantic similarity via `gemini-embedding-001` cosine distance) excels at **concepts & synonyms**:
  * Query: *"autonomous agent orchestration"* matches resume bullet *"multi-agent workflows using LangGraph"*.
* **BM25 keyword search** (sparse TF-IDF family via `rank_bm25`) excels at **exact acronyms, versions, and tool names**:
  * Query: *"SCD Type 2 AWS DMS MCP dbt"* guarantees exact token matches aren't blurred by semantic embeddings.
* **Reciprocal Rank Fusion (RRF)** combines both ranked lists without fragile score normalization:

$$\text{RRF}(d) = \sum_{r \in \{\text{dense},\,\text{bm25}\}} \frac{1}{k + \text{rank}_r(d)} \quad (k = 60)$$

Chunks that rank high in **both** semantic meaning *and* exact keyword overlap automatically rise to the top.

### 6.2 The 4 Logical Collections

| Collection | Indexed By | Chunking Strategy | Key Metadata | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **`candidate_knowledge`** | Stage 0 (resume upload & extra brag/project notes) | **Semantic section-based:** 1 chunk per summary, skill group, **individual experience bullet**, education, certification | `doc_id`, `doc_type`, `section`, `company`, `role`, `is_verified: true`, `content_hash` | Grounded source of truth for Agents 2, 3, and 4 |
| **`job_descriptions`** | Agent 1 (every newly added job) | **JD section-based:** splits on headings (`Responsibilities`, `Requirements`, `Nice to Have`, `About`, `Benefits`) and slices sections >1100 chars | `job_id`, `company_name`, `profile_name`, `job_type`, `location`, `posted_at` | Enables focused JD retrieval for Agents 2 & 4 |
| **`qa_memory`** | Stage 4 Approval Gate (user-confirmed answers) | **1 chunk per Q&A pair** | `qa_id`, `question_category`, `portal_category`, `approved_by_user: true` | **Feedback loop** — Agent 4 reuses answers you previously confirmed |
| **`gap_history`** | Agent 2 & Agent 3 | **1 summary chunk per job** | `job_id`, `missing_skills`, `ats_score_before`, `ats_score_after` | Aggregates **Top Recurring Skill Gaps** widget on Overview |

### 6.3 ChromaDB + Automatic Fallback (`rag/store.py`)
* Primary backend: **`chromadb.PersistentClient(path="data/chroma_db")`** using cosine HNSW space.
* **Dimension-change protection:** If you first test offline (`384-dim` local hash vectors) and later add a `GEMINI_API_KEY` (`3072-dim` Gemini embeddings), `store.py` automatically detects the dimension mismatch, recreates the collection cleanly, and re-indexes without crashing!
* **Graceful fallback:** If ChromaDB fails to import or initialize, `store.py` transparently falls back to a thread-safe `fallback_vectors.json` file with exact cosine similarity math.
* **Metadata sanitization:** Converts list values to comma-separated strings since ChromaDB metadata only accepts `str | int | float | bool`.

### 6.4 Citation Grounding Across Agents
Every retrieved chunk carries a deterministic ID like `cand_base_resume_exp_002_a4f91c2b`.
* **Agent 2** records `citations[]` in the `.md` / `.docx` gap report.
* **Agent 3** stores `source_chunk_ids[]` on every tailored bullet and saves the JSON diff sidecar for the UI.
* **Agent 4** records `qa_citation_ids[]` showing which resume/memory chunks grounded the cover note.

---

## 7. Deep Dive: All 5 Agents & LangGraph Orchestration

### Orchestrator (`backend/app/agents/graph.py`)
* Builds a **LangGraph `StateGraph(PipelineState)`** chaining `agent1 → agent2 → agent3 → agent4 → END`.
* Supports `stop_after_stage` (e.g., clicking **Run Agent 1** on the Jobs page stops right after `agent1`).
* **Architectural safety:** `agent5` is deliberately *not* connected as an automatic edge in the background graph — it can **only** be invoked via the explicit Stage 4 UI approval endpoint (`POST /api/approval/{job_id}/approve`).

### Stage 0 — Resume Ingestion (`agents/resume_parser.py`)
* Extracts raw text using `pypdf` (PDF), `python-docx` (paragraphs + tables), or UTF-8 read (TXT/MD).
* Runs deterministic regex extraction first (email, phone, LinkedIn, GitHub, years of experience, known skills catalog).
* If Gemini is configured, calls `generate_structured(..., _ExtractedProfileLLM, tier="flash")` with PII masking to refine headline, summary, target roles, search queries, experience bullets, education, and certifications.
* Preserves your manually entered preferences (`notice_period`, `right_to_work_uk`, `visa_sponsorship_needed`, `enabled_job_types`, `min_match_score`) when you re-upload a newer resume!

### Agent 1 — Job Discovery (`agents/agent1_discovery.py`)
* Calls all configured sources in parallel/sequence:
  * **Adzuna UK API** (`sources/adzuna.py`) — aggregates UK job boards with `max_days_old`, `sort_by=date`.
  * **Reed.co.uk API** (`sources/reed.py`) — Basic Auth API with explicit `permanent`, `contract`, `temp`, `partTime`, `fullTime` flags.
  * **Public ATS JSON Feeds** (`sources/ats_public.py`) — zero-key official endpoints for Greenhouse, Lever, and Ashby boards configured in `PUBLIC_ATS_BOARDS`.
  * **Sample UK Jobs** (`sources/mock_uk.py`) — 5 realistic UK roles spanning **Permanent, Part-Time, Contract, and Fixed-Term** (used only when no live keys exist and `ENABLE_MOCK_SOURCES_WHEN_NO_KEYS=true`).
* **Job Normalization (`sources/job_normalizer.py`):** Maps messy source text into clean fields:
  * `job_type`: `Permanent` | `Full-Time` | `Part-Time` | `Contract` | `Temporary` | `Fixed-Term` | `Internship/Graduate` | `Unknown`
  * `employment_schedule`: `Full-Time` | `Part-Time` | `Flexible` | `Unknown`
  * `contract_duration`: regex extraction (e.g., `6 months`, `12 months`)
  * `work_mode`: `Remote` | `Hybrid` | `Onsite` | `Unknown`
  * `portal_category`: `Greenhouse` | `Lever` | `Ashby` | `Direct Email` | `External / Login Required`
* **Scoring (0–100):** Weighted formula combining title alignment (max 30), skill keyword hits (9 pts if in title, 5 pts if in JD, capped at 65), and UK/remote bonus (5 pts).
* **Deduplication:** Computes `dedup_key = normalized(company) | normalized(title) | normalized(city)` and `job_id = {source}_{sha1[:10]}`. Skips duplicates across sources before writing to `data/jobs.csv` and indexing each new JD into RAG `job_descriptions`.

### Agent 2 — Gap Analysis (`agents/agent2_gap.py`)
* Picks jobs with `status = discovered`.
* Retrieves top-8 verified candidate chunks + top-4 JD chunks via Hybrid RAG.
* Calls **Gemini Pro** (`generate_structured(..., GapAnalysisResult)`) — or deterministic skill diff fallback — to produce:
  1. `matched_strengths`
  2. `missing_items` (`Required` vs. `Nice-to-have`)
  3. `removable_or_trim_items` (existing skills/content not relevant to this role)
  4. `summary_recommendation`, `skills_order_recommendation`, `experience_recommendations`
  5. `blocker_warnings` (e.g., UK security clearance)
  6. `ats_score_before` (0–100 baseline)
* Writes **2 files per job** in `data/gap_reports/`: `{job_id}_..._gap.md` and `.docx`.
* Indexes summary into RAG `gap_history` (powering the Overview **Top Recurring Gaps** widget) and updates `data/jobs.csv` → `status = analyzed`.

### Agent 3 — ATS Resume Tailoring (`agents/agent3_tailor.py`)
* Picks jobs with `status = analyzed`.
* Reads Agent 2's `.md` gap report + retrieves top-10 verified candidate chunks with `chunk_id`s.
* Calls **Gemini Pro** (`generate_structured(..., TailoredResumeContent)`) — or deterministic bullet-reordering fallback — following strict anti-hallucination prompt rules.
* **Claim Verification Pass (`verify_resume_claims`):**
  * Extracts all percentages/metrics from the tailored summary and bullets using regex `(?<!\d)\d+(?:\.\d+)?%`.
  * Checks every percentage against the uploaded base resume; if any metric doesn't exist verbatim in the source resume, sets `integrity_check_passed = False` and attaches a visible warning banner in Stage 3 UI!
* Computes `ats_score_after` (JD skill coverage after tailoring).
* Renders **3 files per job** in `data/tailored_resumes/`: `.docx`, `.pdf`, and `.json` (structured sidecar powering the Before/After Diff UI).
* Updates `gap_history` with ATS lift and updates `data/jobs.csv` → `status = resume_ready`.

### Agent 4 — Form Detection, Prefill & Drafts (`agents/agent4_prefill.py`) — *NO Submit*
* Picks jobs with `status = resume_ready`.
* Detects portal category (`Greenhouse`, `Lever`, `Ashby`, `Direct Email`, `External / Login Required`).
* Retrieves `qa_memory` from RAG so previously approved answers (Right to Work, sponsorship, notice period, salary expectation) auto-populate consistently.
* **Flags legal / sensitive fields** that have no verified answer as `status = "needs_user_input"` — Agent 4 **never guesses** legal declarations.
* Drafts a tailored UK-English cover note (120–180 words) using **Gemini Flash** + verified resume chunks + `qa_memory` style examples.
* **Optional Playwright Read-Only Preview:** For live Greenhouse/Lever/Ashby URLs (when Playwright Chromium is installed), opens the page headlessly **without submitting**, checks for CAPTCHAs/anti-bot text, and saves a `_preview.png` screenshot for inspection in Stage 4 UI.
* Saves `data/prefills/{job_id}_prefill.json` and updates `data/jobs.csv` → `status = awaiting_approval`.

### Agent 5 — Apply Action & CSV Finalizer (`agents/agent5_apply.py`)
* **Strict Gate Check:** Immediately returns `status = "blocked"` if `row["approved_by_user"] != "YES"`.
* Routes by portal mode:
  1. **`email_smtp`** (`Direct Email`): Sends the approved cover note + attached Agent 3 PDF via SMTP (for sample demo URLs, simulates cleanly with a `DEMO-EMAIL-...` confirmation ref without sending a real email).
  2. **`assisted_playwright`** (`Greenhouse` / `Lever` / `Ashby`): Launches a **visible** Playwright Chromium browser, fills approved standard inputs (`first_name`, `last_name`, `email`, `phone`) and attaches the tailored PDF resume. **Immediately stops** if any CAPTCHA/reCAPTCHA/hCaptcha/Turnstile is detected and sets `needs_manual_action`. For sample URLs, simulates cleanly with `DEMO-ATS-...`.
  3. **`manual_pack`** (`External / Login Required` portals like LinkedIn, Indeed, Reed, Workday): Prepares the approved pack and sets `needs_manual_action` until you click **`Confirm Applied`** in Stage 5 UI.
* Atomically updates `data/jobs.csv` (`applied_flag = YES`, `applied_at`, `application_mode`, `confirmation_ref`, `error_or_notes`).

---

## 8. Document Generation Layer (DOCX & PDF)

### Gap Report Renderer (`backend/app/docs/gap_renderer.py`)
* **Markdown (`.md`)**: Clean structured headings for fast rendering in the Stage 2 UI.
* **Word (`.docx`)**: Built with `python-docx` with styled headings, margins, bullet lists, and RAG source citations.

### ATS-Safe Resume Renderer (`backend/app/docs/resume_renderer.py`)
Why single-column layouts? Many ATS parsers scramble text inside multi-column tables, text boxes, or graphics.
* **Word (`.docx`)**: Editable single-column Calibri document with crisp hierarchy (`Summary`, `Core Technical Skills`, `Professional Experience`, `Education`, `Certifications`).
* **PDF (`.pdf`)**: Pure-Python **ReportLab** (`A4` page size, `Helvetica` family, subtle sky-blue `HRFlowable` dividers, HTML-escaped content). Chosen specifically over WeasyPrint/LibreOffice so it renders reliably on Windows with **zero native GTK/DLL dependencies**.

---

## 9. Storage & Local Databases

JobHunt AI uses **100% local, embedded storage** inside `C:\AI-Projects\jobhunt-ai\data\`:

### 9.1 Master CSV Tracker (`data/jobs.csv`) — `storage/csv_store.py`
* **Why locked atomic writes?** If the 2-hour scheduler and the web UI ever touch `jobs.csv` simultaneously, naive `open("w")` calls corrupt the file.
* `CSVJobStore` enforces **three guarantees**:
  1. **Cross-process lock:** `filelock.FileLock("jobs.csv.lock", timeout=15)`
  2. **Rolling backups:** Copies the previous CSV into `data/backups/jobs_<timestamp>.csv` (keeps latest 20 snapshots).
  3. **Atomic replace:** Writes UTF-8-BOM (`utf-8-sig`, Excel-friendly!) to a temp file in the same directory, then calls `os.replace(tmp, jobs.csv)`.

**All 46 columns grouped by stage:**
* **Identity:** `job_id`, `dedup_key`, `source`, `discovered_at`, `last_updated_at`, `status`
* **Company & Role:** `profile_name`, `company_name`, `company_details`, `location`, `work_mode`
* **Job Type (All Types):** `job_type`, `employment_schedule`, `contract_duration`, `raw_job_type`
* **Pay & Dates:** `salary_min`, `salary_max`, `currency`, `posted_at`
* **Content & Portal:** `job_description`, `apply_portal`, `portal_category`, `apply_url`, `source_url`
* **Agent 1:** `match_score`, `match_reason`, `matched_skills`
* **Agent 2:** `gap_report_md_path`, `gap_report_docx_path`, `missing_skills`, `removable_items`, `ats_score_before`
* **Agent 3:** `tailored_resume_docx_path`, `tailored_resume_pdf_path`, `ats_score_after`, `integrity_check_passed`
* **Agent 4:** `prefill_json_path`, `prefill_screenshot_path`, `needs_user_input_count`, `prefill_ready_at`
* **Approval & Agent 5:** `approved_by_user`, `approved_at`, `application_mode`, `applied_flag`, `applied_at`, `confirmation_ref`, `error_or_notes`

### 9.2 SQLite Database (`data/app_state.db`) — `storage/sqlite_store.py`
Thread-safe SQLite database with **7 tables** (all operational tables strictly scoped by `profile_id`):

| Table | Stores |
| :--- | :--- |
| `profiles` | Multi-profile registry (`profile_id`, `display_name`, `full_name`, `headline`, `profile_json`, timestamps) |
| `kv_store` | Tracks `active_profile_id` and key-value preferences |
| `pipeline_runs` | `profile_id`, `run_id`, trigger source (`manual`/`scheduled`), status, active stage, timestamps, JSON summary |
| `run_logs` | `profile_id`, timestamped stage-by-stage log messages streamed to the Overview console |
| `notifications` | `profile_id`, persistent bell history (`event_type`, `title`, `message`, `severity`, `link_path`, `is_read`) |
| `approval_audit` | `profile_id`, immutable audit trail of every `approved`, `skipped`, and `confirmed_applied` action |
| `knowledge_docs` | `profile_id`, metadata for uploaded resumes and extra RAG project/brag docs |

> **Automatic Migration:** On first startup after upgrading from single-profile mode, `AppRuntime._migrate_legacy_single_profile_if_needed()` copies all legacy `data/*` artifacts into `data/profiles/<candidate_slug>/`, remaps CSV & prefill file paths, reassigns SQLite records, and re-indexes RAG chunks with `profile_id`.

### 9.3 ChromaDB Vector Database (`data/chroma_db/`)
Stores embeddings and metadata for all 4 RAG collections (see Section 6).

---

## 10. Real-Time Events, Notifications & Scheduler

### 10.1 SSE Event Bus (`runtime.py`)
Instead of polling the backend every second, the browser opens **one Server-Sent Events (SSE)** connection (`GET /api/events/stream`). Whenever a background thread emits a log, stage change, count update, or notification, `runtime.broadcast()` thread-safely pushes JSON into each subscriber's `asyncio.Queue` via `loop.call_soon_threadsafe(...)`.

Event types pushed:
* `connected` — initial handshake with current running state & unread count
* `pipeline_state` — `{ is_running, run_id, stage }`
* `log` — live agent log line
* `notification` — new approval/completion/error alert
* `counts_updated` — refreshed stage badge counts

### 10.2 Multi-Channel Notifications (`notifications.py`)
1. **In-UI Notification Center (Always On):** Persisted in SQLite + pushed via SSE → updates header bell badge, dropdown feed, and pops a 7-second bottom-right toast banner.
2. **Windows Laptop Desktop Toast (Default On):** Uses **`winotify`** with a clickable `Open Approval Queue` action launching `http://localhost:5173/approval`. Includes a silent **PowerShell WinRT toast fallback** if `winotify` fails. Batched into **1 summary toast per pipeline run** to prevent notification spam.
3. **Optional Email & Telegram Backups:** Automatically activated if `SMTP_USER`/`SMTP_PASSWORD`/`NOTIFICATION_EMAIL_TO` or `TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID` are set in `.env`.

### 10.3 2-Hour Scheduler (`runtime.py`)
* Powered by **APScheduler (`BackgroundScheduler` + `CronTrigger`)**.
* Timezone: **`Europe/London`** (using `tzdata` on Windows so **GMT ↔ BST** daylight saving transitions never shift the window!).
* Fires at **`08:00, 10:00, 12:00, 14:00, 16:00, 18:00`** daily (`max_instances=1` prevents overlapping runs).
* Can be paused/resumed live from **Schedule & Settings** UI.
* An optional Windows Task Scheduler registration script (`scripts/register_task_scheduler.ps1`) is also provided.

---

## 11. FastAPI Backend & Complete API Reference

Served by `uvicorn` on `http://localhost:8000` (interactive Swagger docs at **`http://localhost:8000/docs`**). Also serves the compiled `frontend/dist` SPA automatically if built.

| Group | Method & Path | Purpose |
| :--- | :--- | :--- |
| **Multi-Profile** | `GET /api/profiles` | List all profiles & active `profile_id` |
| | `POST /api/profiles` | Create a new isolated empty candidate profile |
| | `POST /api/profiles/{profile_id}/activate` | Switch active profile (broadcasts SSE `profile_switched`) |
| | `DELETE /api/profiles/{profile_id}` | Delete profile workspace, SQLite rows & RAG vectors |
| **Health & Stream** | `GET /api/health` | Integration readiness flags (never exposes secrets) |
| | `GET /api/overview` | KPI funnel, stage progress, recurring gaps, scheduler & RAG stats |
| | `GET /api/events/stream` | SSE live event stream |
| **Stage 0 & RAG** | `GET /api/profile` | Current profile, job types, knowledge docs & RAG stats |
| | `POST /api/profile/upload-resume` | Parse PDF/DOCX/TXT/MD & index `candidate_knowledge` |
| | `PUT /api/profile` | Save profile edits & re-index RAG |
| | `POST /api/rag/upload-doc` | Upload extra project/brag note into RAG |
| | `POST /api/rag/reindex` | Re-index candidate + all job description chunks |
| | `POST /api/rag/search` | Live Hybrid RAG retrieval tester |
| | `GET /api/rag/stats` | Collection counts & recurring skill gaps |
| **Pipeline** | `POST /api/pipeline/run` | Start Agents 1–4 in background (optional `stop_after_stage`) |
| | `GET /api/pipeline/runs` | Run history list |
| | `GET /api/pipeline/logs` | Stage-tagged execution logs |
| **Stage 1 (Jobs)** | `GET /api/jobs` | Query `jobs.csv` (`status`, `job_type`, `work_mode`, `search`) |
| | `GET /api/jobs/export-csv` | Download master `jobs.csv` |
| | `GET /api/jobs/{job_id}` | Single job row details |
| | `POST /api/jobs/{job_id}/skip` | Mark job skipped & record audit log |
| **Stage 2 (Gaps)** | `GET /api/gap-reports` | List jobs with gap reports |
| | `GET /api/gap-reports/{job_id}` | Read Markdown report content |
| | `GET /api/gap-reports/{job_id}/download` | Download `.docx` gap report |
| **Stage 3 (Resumes)** | `GET /api/resumes` | List jobs with tailored resumes |
| | `GET /api/resumes/{job_id}` | Structured diff JSON + base summary/skills |
| | `GET /api/resumes/{job_id}/download/{pdf\|docx}` | Download tailored PDF or DOCX |
| **Stage 4 & Gate** | `GET /api/prefills` | List prefill packages (`awaiting_approval` first) |
| | `GET /api/prefills/{job_id}/screenshot` | Serve Playwright preview PNG |
| | `PUT /api/prefills/{job_id}` | Save edited draft fields / cover note |
| | `POST /api/approval/{job_id}/approve` | **HITL Gate:** requires `agreed=true`, updates `qa_memory`, runs Agent 5 |
| **Stage 5 (Applied)** | `POST /api/applied/{job_id}/confirm` | Manual confirmation for external portals (`applied_flag = YES`) |
| | `POST /api/applied/{job_id}/retry` | Retry failed Agent 5 submission |
| | `GET /api/applied/audit` | Approval & submission audit trail |
| **Alerts & Schedule** | `GET /api/notifications` | Fetch notification center list & unread count |
| | `POST /api/notifications/{id}/read` | Mark single alert read |
| | `POST /api/notifications/read-all` | Mark all alerts read |
| | `DELETE /api/notifications` | Clear alert history |
| | `POST /api/notifications/test` | Send live test Windows toast + bell alert |
| | `GET /api/scheduler/status` | Next run time & local UK clock |
| | `POST /api/scheduler/toggle?enabled=...` | Pause or resume 2-hour schedule |

---

## 12. Frontend Architecture (React + Vite + Tailwind)

* **Dev server:** `localhost:5173` proxies all `/api/*` requests to `localhost:8000` (configured in `vite.config.ts`) — zero CORS friction in dev.
* **Shell (`App.tsx`):**
  * Left dark-slate navigation sidebar with live numeric badges (amber pulsing badge when jobs await approval in Stage 4).
  * Top header with active profile name, **Run Pipeline** button, and **`NotificationCenter`**.
  * Persistent **`PipelineStepper`** bar showing end-to-end funnel progress (`0 → 1 → 2 → 3 → 4 → Approval Gate → 5`) and animating whichever agent is currently running.
* **8 Purpose-Built Views:**
  1. `OverviewPage` — KPI cards, job-type distribution bars, RAG recurring skill gaps, 2h scheduler card, and terminal-style live log console.
  2. `ProfileRagPage` — Resume uploader, editable profile & job-type pills, extra RAG document uploader, collection counts, and live **Hybrid Retrieval** test box.
  3. `JobsPage` — Filterable table mirroring `jobs.csv`, click-to-expand job detail drawer, CSV download, and **Run Agent 1** trigger.
  4. `GapsPage` — Master-detail viewer rendering Markdown gap reports, missing-skill chips, and `.docx` download.
  5. `ResumesPage` — Before vs. After comparison, ATS lift pill, Grounded Claim Check badge, honest-gaps warning box, RAG `chunk_id` citations, and PDF/DOCX downloads.
  6. `ApprovalPage` — Dedicated Stage 4 HITL workspace with inline-editable fields (highlighting `NEEDS_USER_INPUT`), editable cover note, optional screenshot preview, agreement checkbox, `qa_memory` feedback toggle, and **Approve & Proceed to Agent 5** button.
  7. `AppliedPage` — Tracks `applied`, `needs_manual_action`, `failed`, and `skipped` jobs with confirmation refs, **Confirm Applied**, **Retry**, and audit trail.
  8. `SettingsPage` — 2-hour UK scheduler pause/resume, **Test Windows Notification** button, and `.env` integration readiness checklist.

---

## 13. Safety, Truthfulness & Compliance Guardrails

| Risk | How JobHunt AI Protects You |
| :--- | :--- |
| **Hallucinated resume claims** | Agent 3 retrieves verified `chunk_id`s from `candidate_knowledge`, prompts strictly prohibit inventing experience, and `verify_resume_claims()` flags ungrounded percentages. |
| **Unintended job applications** | `agent5` is detached from the automatic LangGraph run, refuses execution unless `approved_by_user == "YES"`, and the UI button stays disabled until the agreement checkbox is ticked. |
| **Guessed legal answers** | Right-to-Work, visa sponsorship, and notice-period fields default to `NEEDS_USER_INPUT` if unknown — Agent 4 never fabricates legal declarations. |
| **CAPTCHA / anti-bot violations** | Agent 4 & Agent 5 inspect page text for `recaptcha`/`hcaptcha`/`turnstile`/verification gates and immediately hand off to manual user action — never bypassing them. |
| **Privacy / PII leakage** | `PIIMasker` masks name, email, and phone before sending text to Gemini APIs and restores them locally. |
| **Corrupted master CSV** | `CSVJobStore` uses cross-process `FileLock`, rolling backups (`data/backups/`), and atomic temp-file `os.replace`. |
| **Exposed API keys** | `.env` is gitignored, and `/api/health` only returns boolean readiness flags (`true`/`false`), never key values. |

---

## 14. Demo/Offline Mode vs. Live Production Mode

| Component | Without API Keys (Demo / Offline) | With API Keys in `.env` (Live) |
| :--- | :--- | :--- |
| **Resume Parser (Stage 0)** | Regex + heuristic skill & bullet extraction | Gemini `2.5-flash` structured Pydantic extraction |
| **Embeddings (RAG)** | Local 384-dim feature-hash cosine vectors | `gemini-embedding-001` semantic embeddings |
| **Job Sources (Agent 1)** | 5 realistic sample UK jobs (all job types) | Adzuna UK + Reed.co.uk + Public ATS boards |
| **Gap Analysis (Agent 2)** | Deterministic keyword/section gap diff | Gemini `2.5-pro` deep recruiter gap analysis |
| **Resume Tailoring (Agent 3)** | Skill prioritization + JD-weighted bullet sorting | Gemini `2.5-pro` full rewrite + claim check |
| **Cover Note (Agent 4)** | Clean template using matched resume skills | Gemini `2.5-flash` tailored UK cover note |
| **Email & ATS Apply (Agent 5)** | Safe simulated refs (`DEMO-EMAIL-...`, `DEMO-ATS-...`) | Real SMTP email / visible Playwright prefill |
| **Laptop Toast & UI Bell** | Fully live | Fully live |

> Note: Switching from offline embeddings to `GEMINI_API_KEY` automatically recreates ChromaDB collections on dimension change — click **Re-index** in **Stage 0 · Resume & RAG** after adding your key!

---

## 15. Testing Strategy

Run all tests anytime from `C:\AI-Projects\jobhunt-ai`:
```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests -v
```

`backend/tests/test_pipeline.py` verifies:
1. `test_pii_masking_roundtrip` — ensures names, emails, and phones mask & unmask cleanly.
2. `test_job_type_normalization_all_types` — verifies Permanent, Contract, Part-Time, Fixed-Term, Temporary, and Internship/Graduate mapping.
3. `test_csv_dedup_and_atomic_update` — verifies cross-source deduplication and atomic updates in `jobs.csv`.
4. `test_claim_verification_flags_fabricated_metrics` — passes grounded `40%` claims, rejects invented `93%` claims.
5. `test_schedule_hours_every_2h_8_to_18` — verifies `Europe/London` timezone and `[8, 10, 12, 14, 16, 18]`.
6. `test_clean_resume_filename_format` — verifies `{candidate}_{company}` naming and PDF ligature normalization (`fi`, `fl`, `ffi`).
7. `test_end_to_end_5_agent_pipeline_and_hitl_gate` — runs Stage 0 → Hybrid RAG → Agents 1–4 → verifies `.md`/`.docx`/`.pdf`/`.json` artifacts → asserts Agent 5 is **blocked without approval** → approves → asserts Agent 5 sets `applied_flag = YES`.
8. `test_multi_profile_full_isolation` — proves two different candidates have completely separate `jobs.csv`, artifact folders, `candidate_knowledge`, `qa_memory`, and notifications with zero leakage.

Frontend production type-check & bundle verification:
```powershell
cd C:\AI-Projects\jobhunt-ai\frontend
npm run build
```

---

## 16. How to Extend the Project

* **Add a new UK job board (e.g., Jooble, CWJobs, Totaljobs):**
  1. Create `backend/app/agents/sources/<board>.py` returning dicts using `normalize_job_type`, `detect_work_mode`, and `classify_portal`.
  2. Call it inside `run_agent1_discovery()` in `backend/app/agents/agent1_discovery.py`.
* **Swap ChromaDB for PostgreSQL (`pgvector`):**
  1. Implement the same `upsert`, `delete_where`, `get_all`, `query_dense`, and `stats` methods inside `backend/app/rag/store.py` (no agent code needs to change!).
* **Add another LLM provider (OpenAI / Anthropic / Ollama):**
  1. Update `GeminiClient` in `backend/app/llm/client.py` (or route through LiteLLM) while keeping `generate_text`, `generate_structured`, and `embed_texts` signatures identical.
* **Add a custom ATS portal autofill handler (e.g., Workable, SmartRecruiters):**
  1. Add URL pattern matching in `classify_portal()` (`sources/job_normalizer.py`).
  2. Extend field selectors in `_attempt_assisted_playwright_apply()` (`agents/agent5_apply.py`).
* **Customize the schedule window:**
  1. Change `SCHEDULE_HOURS=8,10,12,14,16,18` and `SCHEDULE_TIMEZONE=Europe/London` in `.env` and restart the backend.

---

## 17. Glossary of Key Concepts

* **Agentic Workflow:** Breaking a complex job into specialized AI steps (agents) that pass structured state forward and verify each other's outputs.
* **LangGraph `StateGraph`:** Orchestration framework modeling agents as graph nodes sharing a typed `PipelineState` dictionary.
* **ATS (Applicant Tracking System):** Recruiting software that parses resumes and ranks candidates against job-description keywords (e.g., Greenhouse, Lever, Ashby, Workday).
* **Hybrid RAG:** Combining semantic **dense vector search** (meaning) with sparse **BM25 search** (exact keywords), merged via **Reciprocal Rank Fusion (RRF)**.
* **HITL (Human-in-the-Loop):** Deliberately pausing automation at a high-stakes step (submitting a real job application) so a human reviews, edits, and authorizes the action.
* **SSE (Server-Sent Events):** Lightweight one-way HTTP stream allowing FastAPI to push live logs, progress updates, and alerts to the browser instantly.
* **Atomic Write:** Writing to a temporary file and replacing the target file in one OS operation so a crash or concurrent reader never sees a half-written `jobs.csv`.
* **PII Masking:** Temporarily hiding personal contact fields before calling external LLM APIs, then restoring them locally.
