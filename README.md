# Kavach

Complaint-to-public-copy platform for sexual-offence cases that hides the survivor's identity from everyone who does
not need it: the public, the wider police force, the assigned officer once her task is done, and anyone who breaks in.
Built for a department hackathon (Problem Statement #2: automated sensitive-data redaction and DLP).

All data in this repository is synthetic. Never load real case files.

## Run it

A local Postgres (Docker), the API (FastAPI, port 8000) and the web app (React + Vite, port 5173).

```bash
docker compose up -d db
```

```bash
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

With no `DATABASE_URL` set, the API runs in demo mode against the local Postgres and creates the tables itself.
Every setting is described in [docs/configuration.md](docs/configuration.md); what changed in v2 and the limits still open are in [CHANGELOG.md](CHANGELOG.md).

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. In the Claude desktop app both servers start from `.claude/launch.json` (`kavach-api`,
`kavach-web`).

### Load the demo story

With the API running:

```bash
cd backend
.venv\Scripts\python -m app.demo
```

This resets everything and loads three cases:

| Case | Who | State |
|---|---|---|
| `KV-2026-BLR-0007` | Child, urgent, English | Insp. Kavitha Rao: accepted, statement scheduled |
| `KV-2026-BLR-0008` | Adult, English | SI Meena Iyer: escalated (not accepted in time) |
| `KV-2026-DEL-0005` | Adult, Hindi | Insp. Neha Verma: sealed, public copy reviewed and released |

## Tests

API suites (they need the local Postgres from `docker compose up -d db`; they use the `kavach_test` database, wiped at
the start of each run, and throwaway keys, never `backend/keys`):

```bash
cd backend
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

| Suite | Checks | Covers |
|---|---|---|
| `test_foundation.py` | 13 | sign-in for every role, one-time codes, sessions, role separation, no plaintext identity in the database file, audit chain |
| `test_police.py` | 30 | allocation, need-to-know views, access isolation, accepting, masked calls, reveals, sealing, supervisor powers, escalation |
| `test_redaction.py` | 21 | name-only vs Kavach scores, the release gate, incomplete forms, copy access, supervisor review, blocked copies, the engine on Hindi and Kannada |
| `test_camera.py` | 11 | camera heartbeat gate (45 s), camera alerts and their severities, one alert per minute per session |
| `test_evidence.py` | 10 | evidence from a detection, encryption with its own key, Cyber Cell only (others "not found"), one upload per detection, type/length/size checks, upload window, retention and hold (also by the background sweeper), the WebM reader |
| `test_attacks.py` | 22 | decoy cases and endpoints, honey credentials, wrong-case lock-out, flood, the security admin's tools, audit tampering |
| `test_rls.py` | 12 | row-level security queried directly as each role, the app role's limits, the decoy probe, superuser refused |
| `test_deadline.py` | 11 | accept deadline: one escalation and Cyber Cell alert, no survivor details, the queue, late accept, reassignment skipping officers who timed out, auto-reassign, concurrent sweeps, the background sweeper |
| `test_transfer.py` | 14 | transfer: old officer locked out, open and pending reveals moved with their time left, new watermark, pre-accept view, expiry before accepting, sealed refusal, Cyber Cell transfer, handover record, survivor's page |
| `test_passkeys.py` | 12 | passkey set-up, sign-in, user verification, wrong origin or person, counter going backwards, lost-device recovery, demo and honey accounts |
| `test_scan_reading.py` | 15 | reading a complaint page in English, Hindi and Kannada into the formatted report (native digits, month names in three languages, letter header and closing, Kannada case endings), unclear-field flags from OCR confidence, a PDF original sealed and revealed, the optional Google reader (consent, rate limit, audit without content, failure) |
| `test_corrections.py` | 4 | change tracking for complaints read from a page: no changes, one corrected field sealed encrypted in the vault with labels only in the audit log and on the case, the reader's version worked out on the server, typed complaints untouched |
| `test_translation.py` | 7 | Bhashini translation with the service replaced: only de-identified text sent (checked against her real details), tokens kept, kept on the case and not sent twice, Kannada, lost placeholders flagged, service down, who may translate, off by default, long text in pieces |
| `test_accounts.py` | 14 | argon2id, staff invites, first security admin, text-message code limits, production seeding, keys from the environment |

Browser checks (headless Chrome with a fake camera; builds the web app, then runs the API on the `kavach_test` database):

```bash
cd frontend
npm run test:e2e
```

They cover the camera gate (blocked, then allowed), the simulated phone blanking the screen, the evidence it
captures (a real still and clip from the test camera, played on the Cyber Cell's alert), the reveal reason box,
the printed public copy (PDF text and metadata), the survivor screens in three languages, quick exit, and a staff
invite from link to passkey set-up and sign-in, the supervisor's queue of cases not accepted in time, a transfer
while the old officer has a reveal open (her view closes; the new officer sees the handover banner), a photo of a
letter filed without typing in any field, a correction marked and counted (the officer sees only the label), a
two-page PDF read into the report (with the review screen in three languages and quick exit from it), an officer
translating a Hindi complaint to English through a local Bhashini stand-in (nothing sent contains her identity),
and the typed path end to end.

## Deploy

The whole project runs as one container: the API serves the built web app.

```bash
docker build -t kavach .
docker run -p 8000:8000 -e DEMO_MODE=true -e LOAD_DEMO=true -e DATABASE_URL=... -e MIGRATION_DATABASE_URL=...   -e KAVACH_VAULT_KEY=... -e KAVACH_LOOKUP_KEY=... kavach
```

Open http://localhost:8000. The demo story loads by itself on first start.

**Render (free):** push this repository to GitHub, then in Render choose New > Blueprint and pick the repository.
`render.yaml` creates one web service from the `Dockerfile`. Any Docker host works the same way (Railway, Fly.io,
Koyeb, a VM); the container listens on `$PORT`.

The data lives in Postgres outside the container (Neon's free tier; see [docs/configuration.md](docs/configuration.md)
for the two database roles and every other setting). Render generates the two encryption keys once and keeps them, so
the data survives redeploys. With `DEMO_MODE=true` anyone with the link can sign in as any demo account.

## Demo accounts

Codes are shown on screen (demo mode); press "Use it".

| Role | Sign in |
|---|---|
| Survivor | phone `9000000001` |
| Officer (woman, child-trained, Bengaluru) | `kavitha.rao` / `kavach@123` |
| Officer (woman, Bengaluru) | `meena.iyer` / `kavach@123` |
| Officer (Bengaluru, the "rogue officer" in the demo) | `rohit.sharma` / `kavach@123` |
| Officer (woman, child-trained, New Delhi) | `neha.verma` / `kavach@123` |
| Supervisor (Bengaluru) | `prakash.reddy` / `kavach@123` |
| Security admin | `anita.desai` / `kavach@123` |
| Honey credentials (a trap) | `sysadmin` / `Kv#Admin@2024`, planted in `backend/legacy/config.old.env` |

Other officers and supervisors are listed on the sign-in screen under "Demo accounts".

## The 7-minute demo

1. **Hook (30 s).** In December 2024 a police website leaked a survivor's FIR; the Madras High Court ordered ₹25 lakh compensation. Kavach makes that leak impossible.
2. **Survivor files (1 min).** Sign in as the survivor and start a complaint. The first step asks for a photo, scan or PDF of her written page: press "Sample page: ಕನ್ನಡ (demo)" (or upload `samples/complaint-hi.png`). The page is read on the device in Kannada, Hindi or English and goes straight to one review screen: the report made from it beside the page, nothing to type. Correct a field to see "Changed by you"; "What your officer will see" shows "Survivor A". Tick "I have checked the report" (it says how many fields she changed) and send. The officer's case sheet later lists the corrected fields by name only. Press Esc to show quick exit.
3. **Allocation (30 s).** The new case goes straight to Insp. Kavitha Rao: a woman officer trained for child cases.
4. **Officer (1 min).** Sign in as `kavitha.rao` and allow the camera: nothing loads until it is on. Open `KV-2026-BLR-0007`. Call survivor (masked). Request "Survivor's name" for "Record her statement": it opens for 60 seconds under a watermark. Hold a phone up to the screen (or press "Simulate a phone (demo)"): the screen blanks and the security monitor gets a camera alert. Start investigation, file the final report: the identity is sealed.
5. **Public copy (1.5 min).** Choose "Public copy": name-only redaction scores 45 and is blocked; Kavach scores 0. Release, then "Print or save as PDF". Copy text out of the PDF: nothing identifying.
6. **Honeypot (1 min).** Sign in as `anita.desai` in a second window. In the first, sign in as `rohit.sharma` and open `http://localhost:5173/police/cases/KV-2026-BLR-0003`: he is thrown out and locked; the monitor turns red. Then run `curl http://localhost:5173/api/admin/export-all`: blocked and alerted.
7. **Numbers and limits (1 min).** Show the evaluation table below and the limits.
8. **Close (30 s).** What a pilot at one police station would need.

## Camera guard

Officers and supervisors must keep their webcam on while using Kavach. In the browser, an object detector (YOLOv8n
trained on Open Images V7, Ultralytics, AGPL-3.0; run with ONNX Runtime Web in a background worker; model and runtime
served by Kavach itself, see `frontend/public/models/README.md`) looks for a **phone, tablet, camera or binoculars**
pointed at the screen. While one is in view, and for 3 seconds after, the whole screen is blanked and the Cyber Cell
gets an alert. A covered lens also blanks the screen. If the camera is blocked or turns off, no case information is
shown, and the server itself refuses police data to any session that has not reported "camera on" in the last 45
seconds (heartbeat every 10 s, unchanged). The Cyber Cell and survivors are not asked for a camera.

Smart glasses and smartwatches are not detected: the model cannot tell them from ordinary glasses and watches, and
officers wear glasses.

### Evidence capture

The browser keeps the last ~5 seconds of camera frames **in memory only**. When a device is detected, the first
detection each minute opens one evidence slot on the server, and the browser records a WebM clip (those 5 seconds,
then until the device has left view, at most 10 seconds more; 320x240, 5 frames a second) and a JPEG still of the
frame with the highest confidence, and sends both once. The server checks the files themselves (JPEG still, WebM
clip whose blocks span at most 20 s, size caps), stores them encrypted with `KAVACH_EVIDENCE_KEY` (separate from the
identity vault key), linked to the alert and the officer, never to a survivor. Only the Cyber Cell can see evidence
(thumbnail and playable clip on the alert, with device, confidence, officer, badge, page and time); every other role
gets "not found", and every view is in the audit log. Evidence is deleted after `EVIDENCE_RETENTION_DAYS` (30) unless
the Cyber Cell holds it. Nothing is captured when nothing is detected. "Simulate a phone (demo)" runs the whole
pipeline with the real camera.

**Privacy change.** Before this version, video never left the officer's computer. Now a short clip and a still leave
it, but only on a detection event, and the officer's camera panel says so. **A legal and policy sign-off (data
protection, staff consent, retention) is needed before real use.**

## Reading a complaint page

The survivor can drop a photo, scan or PDF (PNG, JPEG, WebP or PDF, up to 5 MB and 10 pages) instead of typing.

- **On the device, by default.** `frontend/src/ocr/readDocument.js` renders PDF pages with pdf.js, then for each page
  resizes, converts to grey, stretches contrast, lifts dark photos and removes grain, and reads Kannada, Hindi and
  English together with tesseract.js, turning the page upright if needed. Pages are joined in order. The page image
  does not leave the browser for reading (the engine and language data still download from a public CDN).
- **Confidence is shown.** The form shows how confident the reader was, warns when parts were unclear (handwriting
  reads less well), and marks each filled field that came from unclear words: "This was unclear on your page."
- **The formatted report is filled**, not just the form: name, age, father, mother, school or workplace, address,
  pin, incident date, place and locality, the accused's description, and her account (the letter's body, without the
  station's address, the letter date and the signature). The rules (`backend/app/extract.py`) read Devanagari and
  Kannada digits, month names in all three languages (day-month and month-day), `dd/mm/yyyy`, Hindi school names and
  Kannada relatives' names, and take Kannada case endings off ("ಹೆಬ್ಬಾಳದಲ್ಲಿ" -> "ಹೆಬ್ಬಾಳ").
- **No typing: one review screen.** With a photo, scan or PDF the flow is Upload, then "Check and send": the report
  made from the page beside the original, every field editable in place, required fields that are empty flagged on
  that screen, the urgent flag, "What your officer will see", and one tick, "I have checked the report". Her phone
  comes from her sign-in, never from the page. "No photo? Type your complaint instead" keeps the typed steps unchanged.
- **Change tracking.** Fields she changes are marked "Changed by you", and before sending she sees "You changed N
  fields" with their names. The server works out the reader's version again from the text read from her page (it does
  not trust the browser for it) and compares it with what she sends. Both values of every changed field are sealed in
  the vault (AES-256-GCM, `ocr_corrections`); the audit log (`survivor_corrections`) and the case get only the field
  names and the count. The officer's case sheet says "Read from her page and checked by her" and lists the corrected
  fields as labels ("Corrected by survivor: Address"), never the values.
- **The original is still the record.** The photo, scan or PDF is sealed in the vault as before; officers open it only
  through a 60-second watermarked reveal (PDF pages are drawn as pictures, with no viewer toolbar). The redaction
  engine runs on the fields unchanged.
- **Optional server reader, off by default.** With `OCR_PROVIDER=google` and `GOOGLE_VISION_API_KEY` set, the form
  offers "Read it with Google Cloud Vision instead (better for handwriting)", labelled as sending the page image to
  Google. It is used only when she ticks it; each use is audit-logged without content and rate-limited. Kavach keeps
  nothing from that step.

### OCR accuracy (synthetic evaluation)

`node e2e/ocr-eval.mjs` (from `frontend/`) renders 30 synthetic letters (`e2e/ocr/letters.mjs`, 10 each in English,
Hindi and Kannada, three phrasings, a third with Devanagari or Kannada digits) as images, each once printed and once
under a hard condition (phone photo, rotated 90°, low light, skewed 6°, handwriting-style), plus one two-page PDF per
language: 63 documents. Each is read in headless Chrome with the same reader the form uses, then filled by the
server's rules and compared field by field (exact after normalising; address, school and accused count when word
overlap is at least 80%). Results: `reports/ocr-eval.json`. The 90-complaint redaction set was not used.

| | English | Hindi | Kannada | All |
|---|---|---|---|---|
| Printed (10 each) | 100% | 95% | 93% | 96% |
| Hard conditions (10 each) | 87% | 94% | 96% | 92% |
| Two-page PDF (1 each) | 100% | 100% | 91% | 97% |
| **All 63 documents** | 94% | 94% | 94% | **94%** |

Share of the 11 fields filled correctly. Per field over all documents: name 97%, age 98%, father 98%, mother 94%,
school or workplace 94%, address 86%, pin 89%, incident date 100%, place 90%, locality 94%, accused 97%. Her account
text matched 97% character by character. Reading took 4 to 10 s a printed page and up to 30 s for a rotated one on
this laptop (two runs; slower when the machine was busy).

Be careful with these numbers:
- They are synthetic pages from known templates, and the rules were written with these phrasings in view (three
  general OCR fixes were added after the first run: joiners in Kannada words, "1" read for "I", and a misread "ನಂ."
  ending an address early). Real letters vary more; expect lower.
- **Handwriting is weak.** English in a script font scored 41% of fields (reader confidence about 70, and the form
  flags those fields). The Hindi and Kannada "handwriting-style" pages only jitter a printed font, because no
  Devanagari or Kannada handwriting font is available here, so their high scores say nothing about real handwriting.
  For real handwritten pages the Google reader is the better option, where a deployment allows it; it has not been
  measured here (it needs a key and sends pages to Google).

## Release gate

A public copy is released by its officer only if its risk score is 0 to 2 **and** her form has her father's name,
mother's name and school or workplace (for a court copy, the parents' names). Otherwise a supervisor must open and read
it first. The score alone is not enough: the re-check runs the same detector as the first pass, so a name that was never
in the form and that the rules miss scores 0. On the 90 evaluation complaints the score alone cleared every copy that still leaked.

What this does not cover: with a complete form, a detail spelled differently in her account can still be missed and the
copy released. An independent second detector would be needed for that.

## Measured

`.venv\Scripts\python -m eval.evaluate` runs the redaction engine over 90 synthetic complaints (30 each in English,
Hindi and Kannada) written for evaluation and not used to tune the rules. Results are in `reports/eval-results.json`
and the Phase 7 report.

Device detector (480 x 480 input, one WebAssembly thread): about 290 ms a frame natively on this development laptop's
CPU, a median of 570 ms a frame in Chrome on the same laptop, and 1.2 to 2.7 s a frame in headless Chrome during the
browser checks (sharing the CPU with the test server). The detector checks one frame at a time, so on a slow computer
it simply checks less often. Published accuracy for this model is mAP50-95 18.4 over all 601 Open Images classes;
**accuracy on real phones, tablets and cameras held up to a screen is NOT YET TESTED.**

## What is where

```
backend/app/       API: auth, vault (AES-256-GCM), intake, allocation, police, redaction, copies, security, decoys
backend/eval/      redaction evaluation on a held-out synthetic set
backend/legacy/    planted honey credentials (deliberate)
frontend/src/      React app: survivor, police, security portals; artwork in components/art.jsx
reports/           phase reports (PDF), screenshots, report tooling
samples/           synthetic complaint pages for OCR (the OCR evaluation's letters are in frontend/e2e/ocr/)
```

The database is Postgres (schema in `backend/alembic/versions/`). Production keys come from the environment; in demo
mode missing keys are created in `backend/keys/`, which is never committed.

## Transferring a case

A supervisor (on the case sheet, **Transfer case**) or the Cyber Cell (**Transfer a case**, by case number, without
seeing any case details) can move a case to another officer at its station at any stage before sealing; a reason is
required. Sealed cases must be reopened first. In one transaction:

- The old officer loses the case at once. Every read refuses her; an open reveal view closes within about 3 seconds.
  Opening an old link is recorded but does not count as a wrong-case attempt.
- Pending and approved reveal requests move to the new officer with their clocks unchanged; the watermark shows her
  name and badge. Expired or used requests stay with the old officer.
- The case keeps its stage. The new officer gets a fresh accept window and, until she accepts, sees only category and
  area plus the handed-over requests and their timers. **Those timers keep running; an approval can expire before she
  accepts.** The banner says so.
- The audit log records from, to, who, why and the seconds left on each moved reveal. The new officer sees a handover
  banner; the survivor's tracking page shows her new officer and the date, never the reason.

## Limits

- Detection is rule-based. When a survivor fills in the form, tagged details are caught; when she does not, names
  and places without recognisable patterns can slip through. Every copy is re-scored, medium risk goes to a supervisor,
  and Kavach never claims zero risk.
- OCR runs in the browser but downloads its engine and language data from a public CDN. Handwriting is weak (see
  "OCR accuracy"); fields from unclear words are flagged for her to check. The Google reader is optional and unmeasured.
- Calls are simulated. No SMS provider is connected yet: sign-in codes are shown on screen in demo mode, and outside
  demo mode survivors are sent to the helpline. Translation to English (Bhashini) is optional, off by default, and not
  yet tried against the real service.
- Device detection on real devices is not yet measured (see Measured). A phone shown for less than a second may be
  missed on a slow computer.
- The camera guard is a deterrent, not proof: detection runs in the officer's own browser, so a determined insider
  with developer tools could fake it, and a phone held at an odd angle or far away can be missed. The detector model
  downloads from Google's public model storage on first use; on a computer without a GPU each check takes a few
  seconds, so detection is slower there.
- A blocked client is its address plus its browser signature, so one probe does not lock out everyone behind a shared
  connection. A determined attacker can change the signature; account lock-outs and rate limits still apply.
