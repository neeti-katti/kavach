# Kavach

Complaint-to-public-copy platform for sexual-offence cases that hides the survivor's identity from everyone who does
not need it: the public, the wider police force, the assigned officer once her task is done, and anyone who breaks in.
Built for a department hackathon (Problem Statement #2: automated sensitive-data redaction and DLP).

All data in this repository is synthetic. Never load real case files.

## Run it

Two servers: the API (FastAPI, port 8000) and the web app (React + Vite, port 5173).

```bash
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install fastapi "uvicorn[standard]" cryptography python-multipart pypdf
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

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
| `KV-2026-DEL-0005` | Adult, Hindi | Insp. Neha Verma: sealed, public copy released |

## Tests

API suites (each test gets a fresh, throwaway database and keys; `backend/data` and `backend/keys` are never touched):

```bash
cd backend
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

| Suite | Checks | Covers |
|---|---|---|
| `test_foundation.py` | 13 | sign-in for every role, one-time codes, sessions, role separation, no plaintext identity in the database file, audit chain |
| `test_police.py` | 30 | allocation, need-to-know views, access isolation, accepting, masked calls, reveals, sealing, supervisor powers, escalation |
| `test_redaction.py` | 16 | name-only vs Kavach scores, the release gate, copy access, supervisor review, blocked copies, the engine on Hindi and Kannada |
| `test_camera.py` | 11 | camera heartbeat gate (45 s), camera alerts and their severities, one alert per minute per session |
| `test_attacks.py` | 22 | decoy cases and endpoints, honey credentials, wrong-case lock-out, flood, the security admin's tools, audit tampering |

Browser checks (headless Chrome with a fake camera; builds the web app, then runs the API on a throwaway database):

```bash
cd frontend
npm run test:e2e
```

They cover the camera gate (blocked, then allowed), the simulated phone blanking the screen, the reveal reason box,
the printed public copy (PDF text and metadata), the survivor screens in three languages, and quick exit.

## Deploy

The whole project runs as one container: the API serves the built web app.

```bash
docker build -t kavach .
docker run -p 8000:8000 kavach
```

Open http://localhost:8000. The demo story loads by itself on first start.

**Render (free):** push this repository to GitHub, then in Render choose New > Blueprint and pick the repository.
`render.yaml` creates one web service from the `Dockerfile`. Any Docker host works the same way (Railway, Fly.io,
Koyeb, a VM); the container listens on `$PORT`.

| Setting | Default | Meaning |
|---|---|---|
| `KAVACH_DEMO_MODE` | `1` | Show sign-in codes on screen instead of sending SMS. Anyone with the link can sign in as any demo account. |
| `KAVACH_LOAD_DEMO` | `1` in the container | Load the demo story on start-up when there are no complaints. |
| `KAVACH_DATA_DIR`, `KAVACH_KEYS_DIR` | inside the container | Point at a persistent disk to keep data across restarts. |

On free hosts the storage resets when the service restarts or sleeps; the demo story reloads by itself.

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
2. **Survivor files (1 min).** Sign in as the survivor and start a complaint. The first step asks for a photo of her written page: press "Sample page: ಕನ್ನಡ (demo)" (or upload `samples/complaint-hi.png`). The page is read on the device in Kannada, Hindi or English, the language is detected, and her name, age, father, school, incident date and place are filled in for her to check. Review: "What your officer will see" shows "Survivor A". Send. Press Esc to show quick exit.
3. **Allocation (30 s).** The new case goes straight to Insp. Kavitha Rao: a woman officer trained for child cases.
4. **Officer (1 min).** Sign in as `kavitha.rao` and allow the camera: nothing loads until it is on. Open `KV-2026-BLR-0007`. Call survivor (masked). Request "Survivor's name" for "Record her statement": it opens for 60 seconds under a watermark. Hold a phone up to the screen (or press "Simulate a phone (demo)"): the screen blanks and the security monitor gets a camera alert. Start investigation, file the final report: the identity is sealed.
5. **Public copy (1.5 min).** Choose "Public copy": name-only redaction scores 45 and is blocked; Kavach scores 0. Release, then "Print or save as PDF". Copy text out of the PDF: nothing identifying.
6. **Honeypot (1 min).** Sign in as `anita.desai` in a second window. In the first, sign in as `rohit.sharma` and open `http://localhost:5173/police/cases/KV-2026-BLR-0003`: he is thrown out and locked; the monitor turns red. Then run `curl http://localhost:5173/api/admin/export-all`: blocked and alerted.
7. **Numbers and limits (1 min).** Show the evaluation table below and the limits.
8. **Close (30 s).** What a pilot at one police station would need.

## Camera guard

Officers and supervisors must keep their webcam on while using Kavach. In the browser, a small object detector
(TensorFlow.js COCO-SSD, in a background worker) looks for a phone pointed at the screen a few times a second; while
one is in view, and for 3 seconds after, the whole screen is blanked and the security admin gets an alert. A covered
lens also blanks the screen. If the camera is blocked or turns off, no case information is shown, and the server
itself refuses police data to any session that has not reported "camera on" in the last 45 seconds. Video is never
uploaded or recorded; only "camera on" and short event notes reach the server. The security admin and survivors are
not asked for a camera.

## Measured

`.venv\Scripts\python -m eval.evaluate` runs the redaction engine over 90 synthetic complaints (30 each in English,
Hindi and Kannada) written for evaluation and not used to tune the rules. Results are in `reports/eval-results.json`
and the Phase 7 report.

## What is where

```
backend/app/       API: auth, vault (AES-256-GCM), intake, allocation, police, redaction, copies, security, decoys
backend/eval/      redaction evaluation on a held-out synthetic set
backend/legacy/    planted honey credentials (deliberate)
frontend/src/      React app: survivor, police, security portals; artwork in components/art.jsx
reports/           phase reports (PDF), screenshots, report tooling
samples/           synthetic complaint pages for OCR
```

Encryption keys live in `backend/keys/` and the database in `backend/data/`; neither is committed.

## Limits

- Detection is rule-based. When a survivor fills in the form, tagged details are caught; when she does not, names
  and places without recognisable patterns can slip through. Every copy is re-scored, medium risk goes to a supervisor,
  and Kavach never claims zero risk.
- OCR runs in the browser but downloads its engine and language data from a public CDN; handwriting is weak.
- Calls, SMS and OTP are simulated. No translation.
- The camera guard is a deterrent, not proof: detection runs in the officer's own browser, so a determined insider
  with developer tools could fake it, and a phone held at an odd angle or far away can be missed. The detector model
  downloads from Google's public model storage on first use; on a computer without a GPU each check takes a few
  seconds, so detection is slower there.
- A blocked client is its address plus its browser signature, so one probe does not lock out everyone behind a shared
  connection. A determined attacker can change the signature; account lock-outs and rate limits still apply.
