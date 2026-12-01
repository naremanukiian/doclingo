<div align="center">

# DocLingo

**Certified translation pipeline for relocation documents: OCR, legal-aware machine translation, sworn-translator review and digitally signed notary certification**

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.x-092E20?logo=django&logoColor=white)
![Tesseract](https://img.shields.io/badge/OCR-Tesseract%205-5A5A5A)
![OpenCV](https://img.shields.io/badge/Vision-OpenCV-5C3EE8?logo=opencv&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/DB-PostgreSQL%20%7C%20SQLite-4169E1?logo=postgresql&logoColor=white)
![Tests](https://img.shields.io/badge/tests-75%20passing-2EA44F)
![Languages](https://img.shields.io/badge/languages-EN%20%C2%B7%20HY%20%C2%B7%20RU%20%C2%B7%20FR%20%C2%B7%20DE-0E7C86)

[Overview](#overview) ·
[Quick start](#quick-start) ·
[Architecture](#architecture) ·
[Pipeline](#the-processing-pipeline) ·
[Workflow](#legal-review-workflow) ·
[Security](#trust--security-model) ·
[API](#rest-api) ·
[Configuration](#configuration)

</div>

---

## Overview

Moving to another country means getting a stack of official papers (passports, ID cards, birth and marriage
certificates, property deeds) translated **and** certified. Today that is a slow, manual and expensive chain of
copy-typing, translating, proofreading and stamping.

**DocLingo automates the mechanical parts and keeps humans accountable for the legal parts.** Upload a scan or a
phone photo, and DocLingo:

1. **Straightens and cleans** the image with computer vision (perspective, skew, lighting, orientation).
2. **Reads** it with Tesseract OCR, keeping every word's position and confidence.
3. **Recognises** the document type against a legal **document taxonomy** and extracts structured fields.
4. **Translates each field according to its legal meaning.** Names are transliterated, dates are rewritten in the
   target language's legal style, codes are copied as printed, and free text goes to translation engines.
5. **Queues** the job for a **sworn translator**, who checks the flagged items, then for a **notary**, who certifies it.
6. **Issues** a print-ready PDF and an editable Word file, **digitally signed** (Ed25519) with a QR code that anyone can
   scan to **verify** the certificate publicly.

Languages: **English, Armenian, Russian, French, German**, in any direction. The interface is available in English,
Armenian and Russian.

### Highlights

| | |
|---|---|
| 📷 **Phone photos welcome** | OpenCV finds the paper, removes perspective and skew, evens out lighting and auto-rotates |
| 🧠 **Knowledge-engineered extraction** | Taxonomy of 6 document types with label anchors in 5 languages and layout zones |
| 🛂 **Passport MRZ** | ICAO 9303 TD3/TD1 parsing; check digits *repair* OCR confusions (O↔0, I↔1, S↔5) and cross-check printed fields |
| ⚖️ **Translation by field meaning** | Transliteration, legal date styles, controlled vocabularies, legal glossary, translation memory, then MT |
| 👥 **Four-eyes legal review** | Translator → notary, with gates, mandatory reasons, SLAs and a hash-chained audit trail |
| 🔏 **Verifiable certificates** | Ed25519 signatures, QR codes and a public verification page that re-checks everything |
| 🔐 **Encrypted at rest** | Uploads and page images are Fernet-encrypted and served only through permission checks |
| ⚡ **Asynchronous & live** | DB-backed job queue (`SKIP LOCKED`), multiple workers, retries, live progress over Server-Sent Events |
| 📄 **Side-by-side output** | Original next to translation (PDF), structured JSON, print-ready certified PDF and editable DOCX |

---

## Quick start

### Option A: Docker (PostgreSQL + 2 workers)

```bash
git clone https://github.com/naremanukiian/doclingo.git
cd doclingo
docker compose up --build
# in a second terminal
docker compose exec web python manage.py seed_demo
```

Open **http://localhost:8000**.

### Option B: directly on your machine

**1. System tools**

| OS | Command |
|---|---|
| Ubuntu / Debian / WSL | `sudo apt install tesseract-ocr tesseract-ocr-hye tesseract-ocr-rus tesseract-ocr-fra tesseract-ocr-deu poppler-utils` |
| macOS | `brew install tesseract tesseract-lang poppler` |
| Windows | Use **WSL (Ubuntu)** and follow the Ubuntu line, or use Docker |

**2. Python 3.11+**, then:

```bash
git clone https://github.com/naremanukiian/doclingo.git
cd doclingo
./run.sh
```

`run.sh` creates a virtualenv, installs dependencies, migrates the database, creates the demo users, processes
**6 specimen documents** and starts the server on **http://localhost:8000**.

### Demo accounts (password = username)

| User | Role | Lands on | Can |
|---|---|---|---|
| `client` | Client | *My translations* | Upload documents; see and download only their own |
| `translator` | Sworn translator | *Review queue* | Claim jobs, correct the machine translation, submit to a notary |
| `notary` | Notary | *Review queue* | Claim submitted jobs, return them, certify (sign) or revoke |
| `admin` | Administrator | *Review queue* | Everything, plus `/admin/` |

### Five-minute tour

1. Sign in as **`translator`** → open a document → **Claim for translation review**.
2. Fix or tick the highlighted items (press **J/K** to move, **V** to mark correct; changes save automatically) →
   **Submit to notary**.
3. Sign out, sign in as **`notary`** → **Claim for certification** → compare on the *Final document* tab →
   **Certify & sign**.
4. Sign in as **`client`** → download the certified **PDF** and scan its QR code, or paste the certificate number into
   **Verify a certificate**.

---

## Architecture

```mermaid
flowchart LR
    subgraph Clients
        B[Browser UI<br/>client · translator · notary]
        A[REST API<br/>token auth]
        V[Public verifier<br/>QR / certificate no.]
    end

    subgraph Django["Django web app"]
        W[Views & templates]
        WF[Workflow engine<br/>state machine + gates]
        R[Renderers<br/>PDF · DOCX · JSON · side-by-side]
        SSE[Live progress<br/>Server-Sent Events]
    end

    subgraph Workers["Async workers (thread or run_worker)"]
        P[Pipeline]
        CV[Vision<br/>OpenCV]
        OCR[OCR<br/>Tesseract]
        X[Extraction<br/>taxonomy + MRZ]
        T[Translation<br/>rules · glossary · TM · MT]
    end

    DB[(PostgreSQL / SQLite<br/>jobs · fields · audit chain · TM)]
    FS[(Encrypted file store<br/>Fernet)]
    MT[[MT engines<br/>MyMemory · LibreTranslate · DeepL<br/>Google · Anthropic API]]
    HK[[Webhooks<br/>HMAC-signed]]

    B --> W
    A --> W
    V --> W
    W <--> WF
    W --> R
    W --> SSE
    W -- enqueue --> DB
    DB -- SKIP LOCKED --> P
    P --> CV --> OCR --> X --> T
    T <--> MT
    P --> DB
    P --> FS
    W --> FS
    WF --> DB
    WF --> HK
```

### Tech stack

| Layer | Technology |
|---|---|
| Web framework | Django 5, WhiteNoise for static files, Gunicorn in production |
| Computer vision | OpenCV (headless), NumPy |
| OCR | Tesseract 5 via `pytesseract`; `pdf2image` and Poppler for PDFs |
| Fuzzy matching | RapidFuzz (OCR-typo-tolerant label anchors, fuzzy translation memory) |
| Documents | ReportLab (PDF), python-docx (Word), `qrcode` |
| Cryptography | `cryptography`: Ed25519 signatures, Fernet encryption, SHA-256 hash chains |
| Database | PostgreSQL (multi-worker queue) or SQLite (single machine) |
| Front end | Server-rendered templates + vanilla JS (no build step), self-hosted fonts, works offline |

---

## The processing pipeline

Every upload becomes a `TranslationJob` and flows through an **asynchronous, staged pipeline**. Progress for each
stage streams live to the browser.

```mermaid
flowchart LR
    U[Upload<br/>PDF · PNG · JPG] --> R1[Render<br/>PDF→images]
    R1 --> C[Vision clean-up<br/>quad · deskew · CLAHE · OSD]
    C --> O[OCR<br/>words + boxes + confidence]
    O --> K[Classify<br/>taxonomy match]
    K --> E[Extract fields<br/>anchors · layout · MRZ]
    E --> TR[Translate<br/>by field meaning]
    TR --> Q[Review queue]
```

### 1. Computer vision (`services/vision.py`)
* **Document detection:** finds the paper's four corners in a phone photo and undoes the perspective.
* **Deskew:** projection-profile search for the rotation angle.
* **Lighting:** CLAHE contrast equalisation; denoising only when the image needs it.
* **Orientation:** double-checks 90°/180° rotation with Tesseract OSD.

### 2. OCR (`services/ocr.py`)
Tesseract with per-word bounding boxes and confidence. Low-confidence or tiny missed values get **targeted re-reads**
of just that region.

### 3. Knowledge engineering layer: the document taxonomy (`services/taxonomy.py`)

Each document type is a `DocumentSchema` of `FieldSpec`s. Each field carries its **label anchors in all five
languages**, OCR-typo variants, the **layout zone** where it usually sits on the page, its **kind** (name, date, code,
place, free text…) and whether it is **required**.

| Document type | Example fields |
|---|---|
| **Passport** | type, number, surname, given names, nationality, date/place of birth, sex, issue/expiry dates, authority, MRZ |
| **Identity card** | card number, names, dates, sex, nationality, TD1 MRZ |
| **Birth certificate** | child's name, date/place of birth, father's and mother's names, registration number and date |
| **Marriage certificate** | both spouses, date and place of marriage, registration data |
| **Property deed** | certificate number, owner, address, cadastral number, property type, area |
| **Generic document** | fallback: reading-order paragraphs and headings |

Extraction handles **same-line, label-above and multi-column** layouts, and tolerates OCR typos ("Surnarne" →
Surname).

### 4. Machine-readable zone (`services/mrz.py`)
Full **ICAO 9303 TD3 (passports) and TD1 (ID cards)** parsing. Check digits are used to *repair* typical OCR
confusions and to cross-check the printed fields, so a misread is caught instead of silently certified.

### 5. Translation by field meaning (`services/translators.py`, `glossary.py`, `memory.py`)

| Field kind | Strategy | Example (EN → HY) |
|---|---|---|
| Personal names | Transliteration, never translation; original spelling kept in brackets | `PETROSYAN` → `Պետրոսյան (PETROSYAN)` |
| Dates | Rewritten in the target language's legal style | `14 MAR 1999` → `14 մարտի 1999 թ.` |
| Codes / numbers / MRZ | Copied exactly as printed | `AR1234567` → `AR1234567` |
| Sex, country, area | Controlled vocabularies | `F` → `Իգական` |
| Legal phrases | Legal glossary | `CERTIFICATE OF BIRTH` → `Ծննդյան վկայական` |
| Free text | Exact TM → glossary → fuzzy TM → machine translation | |

**Sensitive values (names, dates, document numbers, sex, country) are never sent to a machine-translation engine.**

Before translation, OCR lines that belong to one sentence are joined, so engines see whole sentences. Engines are
tried in order and each result is cached:

```
Anthropic API → Google Cloud → DeepL → MyMemory (free, no key) → legal glossary only
```

If every engine is unreachable the job still completes from the glossary, and the untranslated lines are flagged
for the reviewer. **Translation memory learns** from every reviewer correction and every certified job, so the same
line is never paid for twice.

### 6. Job orchestration (`services/pipeline.py`)

| Mode | `DOCLINGO_EXECUTION_MODE` | Use |
|---|---|---|
| Thread | `thread` (default) | Job starts in a background thread right after upload; zero setup |
| Worker queue | `worker` + `manage.py run_worker` | Any number of workers; PostgreSQL `SELECT … FOR UPDATE SKIP LOCKED` |
| Synchronous | `sync` | Tests and debugging |

Also: **express jobs first**, automatic **retries** (3 attempts), **stale-job recovery** after a crash, and per-stage
timings exported to Prometheus.

---

## Legal review workflow

The workflow is a strict state machine (`services/workflow.py`). Every transition is permission-checked, logged and
signed into the audit chain.

```mermaid
stateDiagram-v2
    [*] --> queued: upload
    queued --> processing: worker picks up
    processing --> translation_review: pipeline done
    processing --> failed: 3 failed attempts
    failed --> queued: reprocess

    translation_review --> in_translation: translator claims
    in_translation --> translation_review: release
    in_translation --> notary_review: submit (gate: no open flags)
    in_translation --> queued: re-run pipeline

    notary_review --> in_notary: notary claims (four-eyes)
    in_notary --> notary_review: release
    in_notary --> translation_review: return (reason required)
    in_notary --> approved: certify & sign (gate)

    translation_review --> rejected: reject (reason)
    in_translation --> rejected: reject (reason)
    notary_review --> rejected: reject (reason)
    in_notary --> rejected: reject (reason)

    approved --> revoked: revoke (reason)
    approved --> [*]
    rejected --> [*]
    revoked --> [*]
```

**Rules enforced by the engine**

* **Four-eyes:** the translator of a document can never certify it (`DOCLINGO_FOUR_EYES`).
* **Gates:** a job cannot be submitted or certified while any item is flagged or any required field is empty.
* **Ownership:** only the person who claimed a job can edit, release or advance it.
* **Accountability:** returning, rejecting and revoking require a written reason.
* **SLAs:** standard (48 h) and express (12 h) deadlines, overdue tracking, express processed first.
* **No double claims:** transitions lock the row (`select_for_update`).

---

## The finished translation

**PDF** and **Word** downloads are the translation itself, ready to print, sign and submit.

* The document's own heading and issuing authority in the target language, then the translation in the **reading
  order of the original**: label/value rows, paragraphs and headings.
* Translator conventions: `[Photograph of the holder]`, `[Seal]`, `[Signature]`; names with the original spelling in
  brackets when the script differs; codes and MRZ exactly as printed.
* "End of translation", then the **translator's certification** and the **notary's certification** (marked place for
  the ink seal), the certificate number, signature details and a **QR code** to the verification page.
* A copy of the original as an **annex**.
* On every page: language pair and certificate number at the top, "Page *n* of *m*" at the bottom.
* Until a notary certifies it, every page is **watermarked as a draft** in the target language.

The fixed legal wording (certification formulas, "Translation from English into Armenian", page numbering…) lives in
`documents/services/doctext.py` in all five languages, so a lawyer can review it in one place. Word files use Sylfaen
for Armenian and Times New Roman otherwise, so they open correctly on any Windows or Mac.

| Output | Purpose |
|---|---|
| **Certified PDF** | Print-ready translation with certifications, QR and annex |
| **Word (.docx)** | Same content, editable |
| **Side by side (PDF)** | Original page next to the translation, plus a field-by-field table for checking |
| **JSON** | Structured export of every field, block, confidence score and bounding box |

---

## User interface

Each role sees the pages for their job.

* **Clients:** *My translations* shows one card per document with status, a five-step progress bar, the "ready by"
  date and a one-click download once certified. *New translation* is a guided three-step form (file → languages with
  a swap button → standard/express with the exact ready-by time) that validates type, size and language pair before
  uploading.
* **Translators and notaries:** the *Review queue* shows "continue where you left off", then lanes by stage. A
  document opens as a workspace with three tabs:
  * **Check translation:** the original pinned on the left with every field outlined; items on the right in reading
    order, showing only what still needs checking.
  * **Final document:** the original next to the actual PDF the client will receive.
  * **History:** the tamper-evident log.

**Power-user features:** **Ctrl K** / **/** command palette (jump anywhere or type a certificate number) · review
dock with **J/K** (next/previous), **V** (mark correct), **E** (edit) · **1/2/3** switch tabs · **Translate again**
for a fresh MT suggestion · zoom with Ctrl + scroll · **?** lists all shortcuts.

**Design language:** "security printing" taken from real identity documents. Procedurally generated **guilloche
rosettes** sit behind every page, along with a microprint strip, a **holographic notary seal** that tilts with the
pointer and stamps itself on certification, and an OCR scan beam while a page is being read. **UV-lamp mode** turns
the page night-blue and makes the guilloche fluoresce, like a passport under UV light.

**Accessibility:** skip link, landmarks, labelled controls, keyboard-operable tabs, menus and dialogs, WCAG AA contrast
in both themes (checked with axe-core), reduced-motion support, and a bottom tab bar on phones.

**Languages:** the interface is in English, Armenian and Russian (globe menu or browser language). Catalogs are in
`locale/`.

---

## Trust & security model

```mermaid
sequenceDiagram
    autonumber
    participant N as Notary
    participant S as DocLingo
    participant P as Public verifier
    N->>S: Certify & sign
    S->>S: Build canonical payload<br/>(file SHA-256, content hash, people, time)
    S->>S: Sign with notary's Ed25519 key
    S->>S: Append "certified" event to audit hash chain
    S-->>N: Certificate DL-YYYYMMDD-XXXXXXXX + QR
    P->>S: GET /verify/<number>/ (or scan QR)
    S->>S: Re-verify signature · content · source file · chain · revocation
    S-->>P: Valid / revoked / failed (per check)
```

| Control | Implementation |
|---|---|
| **Digital signatures** | Each notary has an Ed25519 key (private key encrypted in the DB); certification signs a canonical JSON payload |
| **Public verification** | `/verify/<number>/` and `/api/verify/<number>/` re-check signature, certified text, source file and audit chain; visitors can upload a file to check it is the original |
| **Tamper-evident audit log** | Every event includes the SHA-256 of the previous one, so any edit or deletion breaks the chain |
| **Encryption at rest** | Uploads and page images are Fernet-encrypted and served only through permission-checked views |
| **Isolation** | Clients only ever see their own documents; reviewers need the right role |
| **API tokens** | Per-user, stored hashed, shown once |
| **Webhooks** | HMAC-SHA256 signed (`X-DocLingo-Signature: t=…,v1=…`) with retries |
| **Retention** | `purge_expired` destroys source scans after N days while certificates stay verifiable |
| **Web hardening** | CSRF on every form, `X-Frame-Options: DENY`, `nosniff`, secure cookies and HSTS behind HTTPS |

---

## REST API

```bash
# create a token (printed once)
python manage.py create_api_token client            # → dl_…

# upload a document (202 Accepted + job JSON)
curl -H "Authorization: Token dl_…" \
     -F file=@passport.jpg -F source_lang=en -F target_lang=hy \
     http://localhost:8000/api/jobs/

# poll a job
curl -H "Authorization: Token dl_…" http://localhost:8000/api/jobs/<id>/

# drive the workflow (translator / notary tokens)
curl -H "Authorization: Token <translator token>" -H "Content-Type: application/json" \
     -d '{"action":"claim_translation"}' http://localhost:8000/api/jobs/<id>/actions/

# public certificate check (no auth)
curl http://localhost:8000/api/verify/DL-20261016-XXXXXXXX/
```

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `GET` | `/api/jobs/` | token | List visible jobs |
| `POST` | `/api/jobs/` | token | Upload (`file`, `source_lang`, `target_lang`, optional `priority`, `requested_type`) |
| `GET` | `/api/jobs/<id>/` | token | Full job: fields, blocks, confidence, status |
| `POST` | `/api/jobs/<id>/actions/` | token | `{"action": …, "note": …}`: `claim_translation`, `submit_to_notary`, `claim_notary`, `approve`, `request_changes`, `reject`, `revoke`, `release_*`, `reprocess` |
| `GET` | `/api/verify/<number>/` | public | Certificate verification result |
| `GET` | `/api/taxonomy/` | public | The document taxonomy |
| `GET` | `/healthz` | public | Liveness + DB check |
| `GET` | `/metrics` | reviewer | Prometheus metrics |

**Webhooks:** add an endpoint in `/admin/` (URL, secret, event names). Verify `X-DocLingo-Signature: t=…,v1=…` as
`HMAC_SHA256(secret, "{t}.{body}")`.

---

## Configuration

Copy `.env.example` to `.env`; existing environment variables take precedence.

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | SQLite | `postgres://user:pass@host:5432/db` |
| `DOCLINGO_EXECUTION_MODE` | `thread` | `worker` (with `manage.py run_worker`) · `sync` |
| `DOCLINGO_TRANSLATOR` | `auto` | `auto` chains all configured engines; or force one: `claude` (Anthropic API), `google`, `deepl`, `mymemory`, `libretranslate`, `offline` |
| `ANTHROPIC_API_KEY` | — | Anthropic API engine (legal register, document context, required terminology) |
| `GOOGLE_TRANSLATE_API_KEY` | — | Google Cloud Translation (supports Armenian) |
| `DEEPL_API_KEY` | — | DeepL |
| `LIBRETRANSLATE_URL` / `_API_KEY` | `http://localhost:5000` | Self-hosted LibreTranslate |
| `MYMEMORY_EMAIL` | — | Raises MyMemory's free quota from ~5k to ~50k chars/day |
| `DOCLINGO_OCR_LANGS` | `eng` | e.g. `eng+hye+rus` |
| `DOCLINGO_OCR_DPI` | `300` | PDF rasterisation DPI |
| `DOCLINGO_MAX_PAGES` | `20` | Page limit per upload |
| `DOCLINGO_ENCRYPTION_KEY` | derived from `DJANGO_SECRET_KEY` | Fernet key for files at rest |
| `DOCLINGO_SITE_URL` | `http://localhost:8000` | Base URL printed in QR codes |
| `DOCLINGO_ISSUER` | `DocLingo Certified Translation Service` | Issuer name on certificates |
| `DOCLINGO_RETENTION_DAYS` | `90` | Used by `purge_expired` |
| `DOCLINGO_FOUR_EYES` | `1` | `0` lets one person translate and certify |
| `DOCLINGO_ORIGINAL_NAME_IN_BRACKETS` | `1` | `0` drops the bracketed original spelling |
| `DOCLINGO_ANNEX_ORIGINAL` | `1` | `0` leaves out the copy of the original |
| `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` | dev values | Set for production |
| `DJANGO_HTTPS` | `0` | `1` behind HTTPS: http→https redirect, HSTS (`DJANGO_HSTS_SECONDS`), secure cookies |

---

## Management commands

| Command | Purpose |
|---|---|
| `seed_demo [--target hy] [--no-jobs]` | Demo users, notary key and 6 processed specimen documents |
| `run_worker [--once]` | Queue worker (run several in parallel on PostgreSQL) |
| `create_api_token <user>` | Issue an API token |
| `verify_certificate <number>` | Verify a certificate from the command line |
| `purge_expired [--days N] [--dry-run]` | Retention purge of source scans |
| `make_samples` | Generate specimen documents (passport, phone photo, ID, birth, marriage, deed) |

---

## Project structure

```
doclingo/
├── config/                  Django settings, URLs, WSGI/ASGI
├── documents/
│   ├── models.py            TranslationJob, Page, ExtractedField, TextBlock, ReviewEvent (hash chain),
│   │                        NotaryKey, TranslationMemory, WebhookEndpoint, ApiToken
│   ├── views.py             Web UI, downloads, SSE stream, verification, REST API, metrics
│   ├── services/
│   │   ├── vision.py        OpenCV: document quad, warp, deskew, CLAHE
│   │   ├── ocr.py           Page loading, Tesseract with boxes and confidence
│   │   ├── taxonomy.py      Document schemas: fields, multilingual anchors, layout zones
│   │   ├── extraction.py    Classification and field extraction
│   │   ├── mrz.py           ICAO 9303 TD1/TD3 parsing and check-digit repair
│   │   ├── normalize.py     Kind-aware values: dates, names, sex codes, countries, areas
│   │   ├── glossary.py      Legal glossary
│   │   ├── memory.py        Translation memory (exact + fuzzy)
│   │   ├── translators.py   Engine chain with caching and fallbacks
│   │   ├── pipeline.py      Async job runner, queue, retries, stage timings
│   │   ├── workflow.py      State machine, gates, four-eyes, certificate verification
│   │   ├── crypto.py        Ed25519 keys and signatures
│   │   ├── storage.py       Fernet-encrypted file storage
│   │   ├── document.py      Format-neutral certified-translation model (feeds PDF and Word)
│   │   ├── pdf.py           Certified PDF
│   │   ├── docx_out.py      Word output
│   │   ├── rendering.py     Side-by-side review PDF, JSON export
│   │   ├── doctext.py       Legal wording in 5 languages
│   │   ├── notify.py        HMAC-signed webhooks
│   │   └── samples.py       Specimen document generator
│   ├── management/commands/ CLI commands
│   ├── templates/           Server-rendered pages
│   ├── static/doclingo/     app.css, app.js, self-hosted fonts
│   ├── fonts/               Noto Sans/Serif (incl. Armenian), IBM Plex Mono for PDFs
│   └── tests/               75 tests
├── locale/                  Armenian and Russian interface catalogs
├── Dockerfile, docker-compose.yml
├── run.sh, Makefile
└── requirements.txt
```

---

## Testing

```bash
python manage.py test documents
```

**75 tests** across vision, OCR, extraction, MRZ, translation engines, pipeline, workflow, security and interface,
including **real Tesseract runs** on generated specimens (passport, phone photo of a passport, ID card, birth and
marriage certificates, deed).

| Suite | Covers |
|---|---|
| `test_pipeline.py` | Every specimen end to end (passport, straightened phone photo, ID card TD1, birth PDF, marriage, deed), full two-stage review with signed certificate, four-eyes rule, revocation, reprocess keeps edits, TM reuse, downloads and QR, API tokens, SSE, express-first and no double claims, retries |
| `test_security.py` | Encryption at rest, client isolation, signature tamper detection, audit-chain edit/deletion detection, public verification, signed webhooks with retries, retention purge, hashed API tokens |
| `test_units.py` | Date parsing in many layouts and languages, transliteration (HY↔Latin, Russian ICAO), controlled vocabularies, MRZ check digits and OCR-confusion repair, layout extraction (same-line, label-above, two columns), classification, taxonomy completeness, glossary |
| `test_engines.py` | MyMemory locales and quota detection, Anthropic API batching and parsing, engine failover and caching, glossary-only fallback, Google, retranslate + autosave |
| `test_documents.py` | Certified passport into Armenian, Word file parity, draft watermarks, every language pair, certification formulas, sentence joining and heading rules |
| `test_vision.py` | Document detection in photos, skew estimation, clean scans left untouched, MRZ repair on real OCR output |
| `test_interface.py` | Role-specific pages, list filters, inline preview, reasons for decisions, Armenian and Russian interface, language switcher |

---

## Internationalisation

After changing interface text:

```bash
python manage.py makemessages -l hy -l ru --no-obsolete
python locale/fill_po.py          # writes locale/translations_{hy,ru}.py into the catalogs
python manage.py compilemessages
```

---

## Deployment checklist

- [ ] `DJANGO_DEBUG=0`, a strong `DJANGO_SECRET_KEY`, correct `DJANGO_ALLOWED_HOSTS`
- [ ] `DJANGO_HTTPS=1` behind TLS
- [ ] PostgreSQL via `DATABASE_URL`, `DOCLINGO_EXECUTION_MODE=worker`, two or more `run_worker` processes
- [ ] A dedicated `DOCLINGO_ENCRYPTION_KEY` (back it up: without it stored files cannot be decrypted)
- [ ] `DOCLINGO_SITE_URL` set to the public URL (printed in QR codes)
- [ ] `purge_expired` scheduled daily (the Docker setup includes it)
- [ ] `python manage.py check --deploy`

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Install Tesseract first` / `Install Poppler first` | Install the system tools from *Quick start* |
| Armenian/Russian scans read poorly | Install `tesseract-ocr-hye` / `-rus` and set `DOCLINGO_OCR_LANGS=eng+hye+rus` |
| Footer says *glossary only* | No MT engine reachable: check your internet connection or add an API key |
| "CSRF verification failed" after signing in in another tab | Reload the page; signing in rotates the security token |
| Jobs stay *Queued* | In `worker` mode, start `python manage.py run_worker` |

---

## Known limits

* Real, worn documents read worse than the specimens; that is what the review stages are for.
* Notary private keys are encrypted in the database. A production service should keep them in an HSM/KMS and follow
  the e-signature law of its jurisdiction (e.g. eIDAS-qualified signatures in the EU).
* LibreTranslate and DeepL don't support Armenian; use MyMemory, Google, the glossary and translation memory for `hy`.

---

<div align="center">

Built by **[Nare Manukyan](https://github.com/naremanukiian)**

</div>
