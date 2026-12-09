# Lost & Found Detective

**Chosen Vertical:** Campus Life — An AI-powered, multi-agent lost-and-found platform that connects lost-item reports with found-item reports, verifies ownership privately, and coordinates safe campus handovers.

---

## 1. Problem & Approach

### The Problem
College campus lost-and-found relies on fragmented group chats, notice boards, and generic forms:
1. **Missed Semantic & Visual Matches:** A student loses a *"Black leather wallet"* at the library while a finder logs a *"Black Fossil purse"* nearby. Keyword-only search misses synonyms (`purse` ↔ `wallet`, `navy` ↔ `dark blue`) and visual cues.
2. **Privacy & Ownership Fraud:** Posting full photos and contents publicly invites fraudulent claims and leaks personal IDs or contact details.

### Approach & Weighted Scoring Logic
Seven specialist agents coordinated by `OrchestratorAgent` score candidate pairs transparently and enforce private ownership verification before handover:

$$\text{Score} = 0.35 \times \text{Image} + 0.25 \times \text{Description} + 0.20 \times \text{Location} + 0.10 \times \text{Time} + 0.10 \times \text{Category}$$

| Factor | Weight | Rationale |
| --- | --- | --- |
| **Image** (`ImageAgent`) | `0.35` | Strongest physical signal: dominant named colour, 64-bin RGB histogram intersection, 64-bit dHash, and shape aspect ratio via Pillow + numpy, optionally enriched by Gemini Vision (`512px` EXIF-stripped JPEG). |
| **Description** (`DescriptionAgent`) | `0.25` | Captures item semantics via stopword filtering, campus synonym canonicalisation, TF-IDF cosine similarity, and optional Gemini semantic scoring + *"Improve my description"* assistant. |
| **Location** (`LocationAgent`) | `0.20` | Models campus building proximity (`library` ↔ `admin_block` = `0.78`); context-aware matching boosts location weight (`0.25`) when both reports occur in the same building. |
| **Time** (`LocationAgent`) | `0.10` | Exponential decay (`exp(-hours / 48)`) prioritises timely finds, penalises impossible pre-loss timestamps, and extends the search window on weekends. |
| **Category** (`MatchingAgent`) | `0.10` | Exact (`1.0`) or related (`phone` ~ `electronics` = `0.60`) category agreement breaks ties cleanly. |

Matches scoring **≥ 0.60** (`MATCH_THRESHOLD`) display an animated SVG percentage ring, text confidence label (`Strong match` / `Possible match` / `Weak match`), a **2-sentence plain-English explanation**, and a suggested campus pickup desk.

---

## 2. Multi-Agent Architecture

```mermaid
flowchart TD
    UI[WCAG 2.1 AA UI + Detective Bot] -->|REST API + Cookie/JWT| API[FastAPI Routers]
    API -->|BackgroundTasks| ORC[OrchestratorAgent]

    BOT[Detective Bot NLP] -->|Pre-fill & Search| API
    API -->|Optional httpx 8s + LRU Cache| GEM[Gemini REST API]

    ORC -->|Visual features + cache| IMG[ImageAgent]
    ORC -->|Synonyms + TF-IDF| DESC[DescriptionAgent]
    ORC -->|Campus graph + weekend window| LOC[LocationAgent]
    IMG & DESC & LOC --> MATCH[MatchingAgent]
    MATCH -->|Ranked matches + 2-sentence why| ORC

    ORC -->|In-app + optional SMTP| NOTIF[NotificationAgent]
    ORC -->|Private Q&A + semantic verify| VER[VerificationAgent]
    VER -->|3 failures -> Lock & Flag| ADMIN[Admin Dashboard + SVG Stats + CSV]
    ORC -->|Log every step| AUDIT[(AgentAuditLog)]
```

---

## 3. How the Solution Works

1. **Conversational Entry (Detective Bot) or Stepper Form:** A student types *"I lost my black Boat earphones near the canteen yesterday evening"* into Detective Bot (`POST /api/chat/detective`). It extracts `category`, `colour`, `brand`, `location`, and `time`, pre-fills the 3-step report form, and previews matching found items.
2. **Upload & Background Analysis:** Attached photos are validated, stripped of EXIF, resized, and cached as feature vectors in SQLite (`ImageAgent`). `OrchestratorAgent` runs pre-filtering and match scoring in a FastAPI `BackgroundTasks` worker so requests stay non-blocking, also checking for duplicate reports and vague-field hints.
3. **Smart Dashboard & Match Detail:** Users filter matches by keyword, category, colour, location, date range, and status (sorted by score or date) and open the **Match Detail** modal showing side-by-side photos, factor bars, AI/local 2-sentence explanation, and suggested pickup desk.
4. **Private Ownership Verification (`VerificationAgent`):** Claimants answer non-leaking questions derived from the finder's normalised private details. `rapidfuzz` (plus optional Gemini semantic matching for phrases like `"navy"` ~ `"dark blue"`) returns `verified`, `rejected`, or `needs_admin_review`. Three failures lock the claim, flag repeated abuse, and escalate to Admin.
5. **Safe Handover & Recovery:** Scheduling handover selects a campus pickup point and time slot and generates a **one-time handover code** (`6` hex chars) visible to both parties. Confirming recovery requires that code (`REPORTED → MATCHED → CLAIM_PENDING → VERIFIED → HANDOVER → RECOVERED`).
6. **Maintenance & Admin Tools:** Lost reports older than `14` days trigger *"Still looking?"* reminders; unclaimed found items older than `30` days are flagged to admins. Admins view live SVG category charts, recovery rates, filtered audit logs, abuse reports, and export recovered items as CSV.

---

## 4. Setup & Run Instructions

### Prerequisites
- Python **3.11+**
- **No paid API key required.** All features work in **Local mode** by default.

### Installation & Local `.env` Setup
```bash
# 1. Install lightweight dependencies
pip install -r requirements.txt

# 2. Create a local .env file from the empty template
cp .env.example .env
```

In your local `.env` (never committed):
- **Without `GEMINI_API_KEY`:** Leaves `GEMINI_API_KEY=` blank. The UI displays a **`Local mode`** badge and uses Pillow + numpy visual hashing, TF-IDF + synonym matching, rule-based Detective Bot parsing, and `rapidfuzz` verification.
- **With `GEMINI_API_KEY`:** Set `GEMINI_API_KEY=your-key` and optionally `GEMINI_MODEL=gemini-2.5-flash`. The UI displays **`AI-enhanced`** and uses `app/services/gemini_client.py` (`httpx`, `8s` timeout, max `1` retry, LRU cache, prompt-injection delimiters). Any API failure or timeout falls back automatically to Local mode.

### Seed Demo, Run & Test
```bash
# Seed the black-wallet demo scenario (student_a, student_b, admin)
python -m app.services.demo_seed

# Start FastAPI server (serves API + offline WCAG 2.1 AA frontend)
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Run full test suite (all Gemini calls mocked; no network needed)
pytest

# Check coverage on agents/ and services/
pytest --cov=app/agents --cov=app/services --cov-report=term-missing
```

Open **http://127.0.0.1:8000** in your browser.

---

## Deployment (Google Cloud Run)

**Live Demo URL:** `<CLOUD_RUN_SERVICE_URL_PLACEHOLDER>`

### Deploy to Cloud Run
```bash
# 1. Authenticate and select your Google Cloud project
gcloud config set project YOUR_GCP_PROJECT_ID

# 2. Build and deploy from source using Dockerfile + .gcloudignore
gcloud run deploy lost-found-detective \
  --source . \
  --region us-central1 \
  --allow-unauthenticated \
  --set-env-vars "APP_ENV=production,COOKIE_SECURE=true" \
  --set-env-vars "SECRET_KEY=$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
```

### Environment Variables
| Variable | Required | Default / Cloud Run Behavior |
| --- | --- | --- |
| `PORT` | Set by Cloud Run | Defaults to `8080`; container binds `0.0.0.0:${PORT:-8080}`. |
| `SECRET_KEY` | Recommended | Signs JWT/session cookies (ephemeral fallback if omitted). |
| `APP_ENV` | `production` | When `production` (or `K_SERVICE` is set), stores SQLite DB at `/tmp/lost_found.db` and uploads at `/tmp/uploads`. |
| `DATABASE_URL` | Optional | Overrides the SQLite path (e.g. external Postgres for persistent production data). |
| `GEMINI_API_KEY` | Optional | Enables AI-enhanced image/description/verification; leave blank for Local mode. |
| `COOKIE_SECURE` | `true` on HTTPS | Enable secure cookies behind Cloud Run HTTPS termination. |

> **Ephemeral Storage Assumption:** On Cloud Run, `/tmp` is an in-memory/ephemeral filesystem scoped per container instance. On startup, the app creates `/tmp/uploads` and SQLite tables and automatically seeds the demo users (`student_a`, `student_b`, `admin`) and black-wallet scenario when the database is empty. For persistent multi-instance storage, configure an external `DATABASE_URL` (e.g. Cloud SQL Postgres) and object storage (Cloud Storage).

---

## 5. How to Register & Demo Walkthrough (< 2 Minutes)

### Registration & Login-First Flow
1. Open `http://127.0.0.1:8000` — logged-out visitors see the **Login / Register** screen directly (all internal pages, dashboard, reports, and directory routes redirect unauthenticated users to `/login`).
2. Select **Register**, enter your **Full Name**, **College Email**, **Password** (with live strength indicator), and **Confirm Password**, accept the campus verification rules, and click **Create Account**. Registration validates and hashes the password (`bcrypt`), sets an `HttpOnly` session cookie, and automatically opens **My Dashboard**.
3. Existing users can sign in with either their **Email or Username**, optionally check **Remember me**, and return to the originally requested safe internal path.

### Demo Walkthrough
Demo credentials created by `python -m app.services.demo_seed` or the **Judge Demo Quick Access** buttons:
- **Student A (Claimant):** `student_a@campus.edu` (`student_a`) / `StudentA@123`
- **Student B (Finder):** `student_b@campus.edu` (`student_b`) / `StudentB@123`
- **Admin:** `admin@campus.edu` (`admin`) / `AdminPass@123`

1. Open `http://127.0.0.1:8000` and click **Login as Student A** under **Judge Demo Quick Access** (or register a new account).
2. View your **Main Dashboard** welcome header, animated KPI counters (`My Lost Reports`, `My Found Reports`, `Possible Matches`, `Items Recovered`), quick actions, and recent **Agent Activity**.
3. Click **Ask Detective Bot** and choose a suggested prompt (`"I lost my black wallet near the library"`) to see instant extraction, 3-step form pre-fill, and candidate found-item preview.
4. On **My Dashboard**, inspect the `"Black leather wallet" ↔ "Black Fossil purse"` animated match score ring (`Strong match` / `Medium match` / `Low match`), filter chips, and **Match Breakdown** modal (side-by-side photos, animated factor bars, 2-sentence explanation, suggested pickup desk).
5. Click **This is mine** to walk through the 1-question-at-a-time verification wizard (`"Student ID 2024CS09, blue metro card"`, `"silver guitar sticker inside"`) → **VERIFIED**.
6. Click **Schedule Handover** to generate the **one-time handover code**, then enter that code and click **Confirm Recovery** → **RECOVERED**.
7. Check the **Agent Activity** panel in the dashboard sidebar to see every verified multi-agent decision, or sign out and click **Login as Admin** to inspect SVG charts, the responsive claim queue table, and CSV export.

---

## 6. UI and Design

- **Design System (`app/static/css/tokens.css`, `base.css`, `components.css`, `pages.css`):** Hand-written offline CSS (zero frameworks, zero CDN, zero web fonts) with an 8px spacing scale (`4/8/12/16/24/32/48/64`), deep indigo primary + warm teal accent, neutral gray scale (`50`–`900`), soft 2-level elevation, inline SVG sprite icons, and identical semantic token names across **Light** and **Dark** themes (`prefers-color-scheme` + persistent header toggle). See [ui-components.md](docs/ui-components.md).
- **Responsive Architecture:** Mobile-first breakpoints at `480px`, `768px`, `1024px`, and `1280px` with zero horizontal overflow from `320px` upward: sticky desktop top navbar + dashboard sidebar (`>=1024px`), collapsible mobile hamburger drawer + authenticated mobile bottom navigation bar (`Dashboard`, `Lost`, `Found`, `Gallery`, `Logout`), stacked card tables on mobile, and bottom-sheet modals / full-screen Detective Bot sheet on phones.
- **Tasteful Motion & Modular JS (`app/static/js/{api,ui,bot,app}.js`):** GPU-friendly CSS transitions (`authEnter`, `ambientFloat`, `staggerUp`, `successPop`, animated score rings, factor progress bars, password strength meter, KPI counter animations) strictly disabled under `prefers-reduced-motion`, plus ES6 modules using `createElement` + `textContent` exclusively (no `innerHTML`), debounced search, in-memory draft autosave, client-side canvas image compression, and loading spinners to prevent double submits.
- **Accessibility (WCAG 2.1 AA):** One `<h1>` per page, semantic landmarks, paired labels and `aria-describedby` inline errors, `44x44px` minimum touch targets, focus trapping + Escape close in dialogs/drawers, arrow-key tab navigation, ARIA live regions, non-colour match labels (`Strong match`, `Medium match`, `Low match`), and `@media (prefers-reduced-motion: reduce)`. See [accessibility-checklist.md](docs/accessibility-checklist.md).

---

## 7. Security, Accessibility, Efficiency & Testing Summary

- **Security:** Pydantic v2 validation on all payloads; zero `innerHTML` with user data; strict CSP (`default-src 'self'`); `bcrypt` password hashing + `HS256` `HttpOnly` cookie/JWT auth (supporting email or username login and 7-day Remember Me); open-redirect path sanitisation (`?next=`); ownership + `require_admin` route guards; sliding-window rate limits on login, verification, chat, and AI endpoints; Pillow-verified `jpeg`/`png`/`webp` uploads (<= 2 MB), EXIF stripped, random UUID filenames stored outside `static/`, served via controlled endpoint; private details normalised and omitted from every API schema; formula-injection-safe CSV export; prompt-injection `<untrusted_data>` delimiters for Gemini.
- **Accessibility (WCAG 2.1 AA):** Light & dark themes (`prefers-color-scheme` + persistent toggle), ≥ 4.5:1 contrast in both themes, skip link, semantic landmarks, labelled controls, keyboard-accessible stepper/dropzone/drawer/modals, ARIA live regions, non-colour match ring + text labels, and `prefers-reduced-motion` support. See [accessibility-checklist.md](docs/accessibility-checklist.md).
- **Efficiency:** Precomputed cached image features at upload; in-memory LRU cache on Gemini calls; `BackgroundTasks` for non-blocking report analysis; candidate pre-filtering by opposite type, category, and time window; SQLite indexes on `report_type`, `category`, `status`, `created_at`; paginated listings; client-side canvas image compression.
- **Testing:** `pytest` suite (`50` tests) covering auth-first gating, agents, weighted scoring, Gemini fallback, upload security, E2E recovery, and UI/accessibility invariants using programmatic Pillow images and mocked `httpx` Gemini responses (no real network calls).

---

## 8. Assumptions & Limitations

- Outbound notifications persist in SQLite and log to console when SMTP is unconfigured; SMS/WhatsApp adapters can be plugged into `NotificationAgent.register_channel()`.
- Campus proximity weights (`DEFAULT_CAMPUS_MAP`) and pickup desks (`DEFAULT_PICKUP_POINTS`) in `app/core/config.py` represent a configurable default campus layout.
- Rate limiting and Gemini response caching are in-memory for single-instance deployments.

---

## 9. Future Improvements

- Multimodal CLIP / SigLIP embeddings for zero-shot visual search.
- LangGraph persistent checkpoints for multi-step admin escalation workflows.
- Twilio / WhatsApp Cloud API adapter via `NotificationAgent.register_channel()`.
- PostgreSQL + Redis backend for multi-worker horizontal scaling.
