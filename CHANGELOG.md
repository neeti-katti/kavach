# Changelog

## After v2: release gate and camera box

- **A copy made from an incomplete form is no longer released on its score alone.** If her form has no father's name,
  mother's name or school/workplace (court copies: the parents' names), the copy goes to a supervisor, with the missing
  details named. Found while evaluating the engine: the re-check uses the same detector as the first pass, so the score
  cleared every copy that still leaked. `redaction.py` is unchanged; the rule is in `routes_copies.py`.
- **Supervisors read the copy on the Approvals page.** "Release" appears only after they open it.
- The demo's Hindi case is now released by SHO Vikram Singh, because its form is incomplete.
- Copies released before this change stay released; check them by hand if their forms were incomplete.
- Not covered: a detail spelled differently in her account than in a complete form.
- **The camera box can be moved** by dragging it (or with the arrow keys on its grip), so it no longer covers buttons.
  It stays on screen, its place is remembered in that tab, and a double-click puts it back. Police pages also leave
  room at the end of the page.
- Tests: 196 API tests and 18 browser checks. The browser suite now pauses for a minute, because it had come up against
  the app's own flood limit.

## Kavach v2 (branch `kavach-v2`)

Seven changes, built in the order 0, 7, 6, 1, 2, 3, 4, 5. Everything earlier still works: the redaction engine and its
scores (`redaction.py` untouched), the vault, "Survivor A", 60-second watermarked reveals, sealing, the honeypot, the
audit chain, the three-language survivor screens, quick exit and the look and feel. All data in demo mode is synthetic.

Tests at the end: 191 API tests and 16 browser checks, all passing.

### 0. Baseline tests committed
- The baseline API suites (foundation, police, redaction, camera, attacks) are committed tests, run by `pytest`.

### 7. Production storage and accounts
- **PostgreSQL** (SQLAlchemy 2 + Alembic migrations, run at start-up) replaces the local database. Neon is the
  suggested free host; tests use a local Postgres in Docker (`docker compose up -d db`).
- **Row-level security** hides case rows a person may not see, as a second wall behind the app's checks. Start-up
  refuses a database role that skips it (outside demo mode).
- **Staff accounts by invite only.** Passwords are hashed with argon2id (older hashes upgrade at the next sign-in). The
  first security admin comes from a bootstrap link. Stations are imported from a CSV file.
- **Survivor sign-in codes** go through an SMS adapter. Only an on-screen demo provider exists; without a provider,
  survivors are sent to the helpline. Codes are limited per number per hour.
- Keys come from the environment; `render.yaml` and `docs/configuration.md` document every setting.

### 6. Passkeys for staff
- Password plus a passkey (fingerprint, face or PIN on the device), set up while accepting the invite.
- A copied passkey (counter going backwards) is refused and raises an alert. A "New device link" handles lost devices.

### 1. Accept deadline
- Cases not accepted in time are escalated once each (safe with several servers), recorded, and alerted to the Cyber
  Cell. Supervisors get a "Not accepted in time" queue; optional automatic reassignment within the station.

### 2. Transfer mid-investigation
- A supervisor or the Cyber Cell can move a case to another officer at its station. The old officer is locked out at
  once (an open reveal view closes); reveals move with their time left and the new officer's watermark. Sealed cases
  must be reopened first. The survivor sees that her officer changed, not why.

### 3. Camera guard with evidence
- Detects phones, tablets, cameras and binoculars (YOLOv8n Open Images model, AGPL-3.0, approved; ONNX Runtime Web, on
  the officer's device).
- On a detection, a still and a short clip are encrypted with their own key, shown only to the Cyber Cell, and
  deleted after `EVIDENCE_RETENTION_DAYS` (default 30) unless held.

### 4. Reading Kannada, Hindi and English pages into the report
- Photos, scans and PDFs (up to 10 pages) are read on the device with preprocessing and upright turning. The reader's
  confidence is shown and fields from unclear words are flagged.
- The full formatted report is filled. The rules handle Devanagari and Kannada digits, month names in three languages,
  letter layout, place, accused and her account.
- Optional Google Cloud Vision reader: off by default, used only with her consent each time.
- Evaluation: 94% of fields correct over 63 synthetic documents (see README, "OCR accuracy").

### 5. Scanned complaints: review only, with change tracking
- With a page, the flow is Upload, then one "Check and send" screen. Nothing has to be typed.
- What she changes from the reader's version is worked out on the server. The values are sealed in the vault; only
  field names and a count go to the audit log and the case. Officers see "Corrected by survivor" labels.

### English translation for officers (added after the seven changes)
- Officers can translate a Hindi or Kannada complaint to English with Bhashini, the Government of India language
  service. Only the de-identified text is sent; identity tokens travel as markers and are checked on return.
- Shown labelled as machine translation, with the original one click away; kept on the case, audit-logged without
  text. Off unless `TRANSLATION_PROVIDER=bhashini` and Bhashini keys are set.

### Final checks
- Configuration guide: key generation, WebAuthn set-up, evidence retention, OCR options, demo-mode behaviour.
- The evidence test hook is now set only in demo mode.

## Limits not closed

- **No SMS provider.** Outside demo mode survivors cannot get a sign-in code and are sent to the helpline. Twilio or
  MSG91 (with DLT registration) plug into `backend/app/sms.py`.
- **Device detection on real devices is NOT YET TESTED.** Only the simulated detection and the model's published
  accuracy (mAP50-95 18.4 over all Open Images classes) are known. A device shown for under a second may be missed on
  a slow computer. The camera guard deters; it cannot stop a determined insider.
- **Handwriting is weak on the device.** English in a script font scored 41% of fields. The Hindi and Kannada
  "handwriting-style" test pages are jittered print, so there is no real handwriting result for those languages. The
  Google reader is unmeasured (it needs a key).
- **OCR accuracy is on synthetic letters** whose phrasings the rules were written for; real letters will score lower.
- **OCR engine data comes from a public CDN** at first use (the page image itself stays on the device).
- **Survivor corrections** are sealed but there is no screen to read the values yet.
- **Evidence capture needs legal and policy sign-off** (data protection, staff consent, retention) before real use.
- **Calls are simulated.**
- **Bhashini translation is untried against the real service** (needs keys). Its free keys are for proof-of-concept
  use; production needs an agreement with Bhashini. Translation quality is unmeasured.
- One browser-check run failed to fetch the PDF reader's worker file from the local test server. It has not recurred
  in later runs; the cause is not confirmed.
