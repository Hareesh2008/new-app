# Lost & Found Detective

**Chosen Vertical:** Campus Life — An AI-powered, multi-agent lost-and-found platform that connects lost-item reports with found-item reports, verifies ownership privately, and coordinates safe item return across a college campus.

---

## 1. Problem & Approach

### The Problem
On college campuses, lost-and-found workflows typically rely on fragmented WhatsApp groups, notice boards, or generic spreadsheets. Two major problems follow:
1. **Low Match Discovery:** A student reports a *"Black leather wallet"* at the library, while a finder logs a *"Black Fossil purse"* nearby. Exact keyword search misses synonyms and visual similarity.
2. **Ownership Fraud & Privacy Leaks:** Posting full photos and contents publicly lets anyone claim an item, while exposing contact info or ID numbers creates privacy risks.

### Our Multi-Agent Approach & Scoring Formula
**Lost & Found Detective** uses seven specialized agents coordinated by an `OrchestratorAgent` to score candidate pairs transparently and verify ownership privately before handover.

Each candidate pair is scored with a configurable weighted formula (`app/core/config.py`):

$$\text{Score} = 0.35 \times \text{Image} + 0.25 \times \text{Description} + 0.20 \times \text{Location} + 0.10 \times \text{Time} + 0.10 \times \text{Category}$$

| Factor | Weight | Rationale |
| --- | --- | --- |
| **Image** (`ImageAgent`) | `0.35` | Strongest physical signal: dominant named colour, 64-bin RGB histogram intersection, 64-bit dHash perceptual similarity, and aspect-ratio shape (with optional Gemini Vision hints). |
| **Description** (`DescriptionAgent`) | `0.25` | Captures item semantics even across phrasing differences (`purse` ↔ `wallet`, `mobile` ↔ `phone`) via stopword removal, synonym canonicalisation, and TF-IDF cosine similarity. |
| **Location** (`LocationAgent`) | `0.20` | Campus zones are connected (`library` ↔ `admin_block` = `0.78`, `library` ↔ `canteen` = `0.72`); items found near the loss site rank higher. |
| **Time** (`LocationAgent`) | `0.10` | Smooth exponential decay (`exp(-hours / 48)`) prioritises timely finds while penalising impossible found-before-lost timestamps. |
| **Category** (`MatchingAgent`) | `0.10` | Exact (`1.0`) or related (`phone` ~ `electronics` = `0.60`) category agreement breaks ties cleanly. |

Matches scoring **≥ 0.60** (configurable via `MATCH_THRESHOLD`) are surfaced with a percentage, accessible text confidence label (`High` / `Medium` / `Low`), and a factor-by-factor `reasons` breakdown.

---

## 2. Multi-Agent Architecture

```mermaid
flowchart TD
    U[Student / Admin UI] -->|Report / Claim / Review| API[FastAPI Routers]
    API --> ORC[OrchestratorAgent]

    ORC -->|1. Extract & compare visual features| IMG[ImageAgent]
    ORC -->|2. Normalise & TF-IDF score| DESC[DescriptionAgent]
    ORC -->|3. Campus graph & time decay| LOC[LocationAgent]
    IMG & DESC & LOC --> MATCH[MatchingAgent]
    MATCH -->|Ranked matches >= 0.60| ORC

    ORC -->|4. Notify reporters| NOTIF[NotificationAgent]
    ORC -->|5. Generate private Q&A & fuzzy verify| VER[VerificationAgent]
    VER -->|>= 0.72 Verified| ORC
    VER -->|3 failures -> Lock & Escalate| ADMIN[Admin Review Queue]

    ORC -->|Log every step| AUDIT[(AgentAuditLog / UI Activity Panel)]
```

---

## 3. How the Solution Works (Black-Wallet Example)

1. **Report Lost (`student_a`):** Aarav submits a lost `"Black leather wallet"` (`category=wallet`, `colour=black`, `brand=Fossil`, `location=library`) with a photo.
2. **Feature Caching (`ImageAgent`):** At upload time, the image is validated, stripped of EXIF, resized, and cached as a dominant colour (`black`), 64-bin RGB histogram, dHash, and aspect ratio — never recomputed during matching.
3. **Report Found (`student_b`):** Maya submits a found `"Black Fossil purse"` near the library, adding **Private Identifying Details** (`"Student ID 2024CS09, blue metro card, silver guitar sticker inside"`). Those details are normalised and never returned by any API endpoint.
4. **Pre-filtering & Scoring (`OrchestratorAgent` + `MatchingAgent`):** Opposite-type active candidates within the configured time window and compatible categories are scored via the weighted formula, producing a **High/Medium confidence** match (`>= 60%`) with 5 human-readable factor reasons.
5. **Private Ownership Verification (`VerificationAgent`):** When Aarav clicks **Claim & Verify Ownership**, `VerificationAgent` asks safe prompts (e.g., *"What cards, cash, or contents were inside the item?"*) and compares his answers via `rapidfuzz` fuzzy matching.
6. **Handover & Recovery:** Passing verification moves the state machine (`REPORTED → MATCHED → CLAIM_PENDING → VERIFIED → HANDOVER → RECOVERED`). Three failed attempts lock the claim and escalate it to `admin` for manual review.

---

## 4. Setup & Run Instructions

### Prerequisites
- Python **3.11+**
- Zero paid API keys required (works 100% locally by default)

### Installation & Configuration
```bash
# 1. Install lightweight dependencies
pip install -r requirements.txt

# 2. (Optional) Copy environment template
cp .env.example .env
```

Key optional environment variables in `.env`:
- `SECRET_KEY`: Random string used to sign JWT/session cookies.
- `GEMINI_API_KEY`: Optional; if set, `ImageAgent` enriches local features with Gemini Vision and falls back automatically on any error.
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`: Optional; if blank, `NotificationAgent` logs emails to console while storing in-app notifications in SQLite.

### Seed Demo Data, Run & Test
```bash
# Seed the black-wallet demo scenario (student_a, student_b, admin + sample images)
python -m app.services.demo_seed

# Start the FastAPI server (serves API + WCAG 2.1 AA frontend)
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Run full test suite
pytest

# Run tests with coverage on agents/
pytest --cov=app/agents --cov-report=term-missing
```

Open **http://127.0.0.1:8000** in your browser.

---

## 5. Demo Walkthrough for Judges (Under 2 Minutes)

Demo credentials created by `Load Demo Scenario` or `demo_seed`:
- **Student A (Claimant):** `student_a` / `StudentA@123`
- **Student B (Finder):** `student_b` / `StudentB@123`
- **Admin:** `admin` / `AdminPass@123`

### 10-Step Judge Flow
1. Open `http://127.0.0.1:8000` and click **Load Demo Scenario** in the header.
2. Observe the **Public Found Items** list: `"Black Fossil purse"` appears with **zero private details** and no contact email exposed.
3. Click **Sign In / Register** and sign in as `student_a` (`StudentA@123`).
4. Open **My Dashboard & Matches** to see the `"Black leather wallet" ↔ "Black Fossil purse"` match with percentage score, text confidence badge, and 5-factor `reasons` breakdown.
5. Open **Agent Activity** to inspect the multi-agent audit trail (`ImageAgent`, `MatchingAgent`, `NotificationAgent`, `OrchestratorAgent`).
6. Return to **My Dashboard**, check the unread match notification, and click **Mark as read**.
7. Click **Claim & Verify Ownership** on the match to view `VerificationAgent`'s non-leaking ownership questions.
8. Enter `"Student ID 2024CS09, blue metro card"` and `"silver guitar sticker inside"` and submit — status transitions to **VERIFIED**.
9. Click **Move to Handover**, then **Mark Recovered** — both reports reach **RECOVERED** in the state machine.
10. *(Optional escalation check)* Sign in as `admin` (`AdminPass@123`) to open **Admin Review** and inspect the full system audit trail and escalated claims queue.

---

## 6. SECURITY

Security controls implemented throughout the codebase:
- **Input Validation & XSS Prevention:** All API inputs validated via strict Pydantic v2 schemas (`app/schemas/`); frontend builds DOM exclusively with `document.createElement` and `.textContent` (zero `innerHTML` with user data) alongside a strict `Content-Security-Policy` header.
- **Image Upload Hardening (`app/services/image_service.py`):** Allows only `.jpg`/`.jpeg`/`.png`/`.webp`, verifies actual image headers via Pillow `verify()`, enforces 2 MB max size (`HTTP 413`), strips all EXIF/GPS metadata via re-encoding, assigns random UUID filenames, stores files outside `app/static/` in `uploads/`, blocks path traversal, and serves images through an authenticated endpoint (`GET /api/items/{id}/image`).
- **Privacy of Verification Secrets:** Finder `private_details` are normalised on ingestion and stored in `private_details_normalized`, which is **omitted from every Pydantic response schema** and never returned by any endpoint.
- **Authentication & Authorisation:** Passwords hashed with `bcrypt`; sessions use signed `HS256` JWTs in `HttpOnly`, `SameSite=Lax` cookies (or `Bearer` header); every endpoint verifies ownership or `admin` role (`require_admin` returns `403` for students).
- **Rate Limiting & SQL Injection Protection:** Sliding-window rate limiting on `/api/auth/login` and `/api/claims/{id}/verify` (`HTTP 429` + `Retry-After`); 100% parameterised SQLAlchemy ORM queries; CORS restricted via env config; defensive headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`).

---

## 7. Accessibility, Efficiency & Testing Summary

- **Accessibility (WCAG 2.1 AA):** Semantic landmarks (`<header>`, `<nav>`, `<main>`, `<footer>`), skip-to-content link, labelled form controls with `aria-describedby` hints, visible `:focus-visible` outlines, full keyboard navigation, `aria-live` polite/assertive status regions, descriptive `alt` text, ≥ 4.5:1 colour contrast, mobile-first layout, `@media (prefers-reduced-motion: reduce)`, and confidence badges displaying both percentage and text label (never colour alone).
- **Efficiency:** Visual features (`dominant_colour`, 64-bin histogram, 64-bit dHash, aspect ratio) are computed once on upload (resized to 256px) and cached in SQLite; candidate matching pre-filters by opposite type, active status, time window, and category compatibility; SQLite indexes on `report_type`, `category`, `status`, `created_at`; paginated public listings.
- **Testing:** `pytest` + FastAPI `TestClient` suite covering all 7 agents (>90% coverage on `app/agents/`), auth & rate limiting, upload validation & EXIF stripping, authorisation boundaries, frontend safety, demo seeding, and full end-to-end recovery using programmatically generated Pillow images.

---

## 8. Assumptions & Limitations

- **Outbound Channels:** No live SMS/WhatsApp gateway is bundled; `NotificationAgent` persists in-app DB alerts, supports optional SMTP email, and exposes `register_channel()` for future SMS/WhatsApp adapters.
- **Local Vision Fallback:** By default `ImageAgent` runs lightweight Pillow + numpy colour/hash/shape analysis to remain fast, offline-capable, and under the 10 MB repo limit.
- **Campus Map:** Location proximity weights are defined in `DEFAULT_CAMPUS_MAP` (`app/core/config.py`) for a representative campus layout and can be customised per institution.
- **Rate Limiting:** The sliding-window limiter is in-memory for single-process deployments.

---

## 9. Future Improvements

- **Semantic Multimodal Embeddings:** Plug CLIP / SigLIP embeddings into `ImageAgent` and `DescriptionAgent` for cross-modal image-to-text search.
- **LangGraph Stateful Workflows:** Migrate `OrchestratorAgent` pipelines to LangGraph checkpoints for distributed multi-step human-in-the-loop approvals.
- **WhatsApp / SMS Adapters:** Connect Twilio or Meta Cloud API via `NotificationAgent.register_channel("whatsapp", ...)`.
- **Redis & Postgres:** Swap `DATABASE_URL` to PostgreSQL and back rate limiting with Redis for horizontal scaling.
