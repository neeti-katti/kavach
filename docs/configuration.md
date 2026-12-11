# Configuration

Kavach reads every setting from the environment. Nothing secret lives in the repository.

## Two modes

| | Demo mode (`DEMO_MODE=true`) | Real deployment (`DEMO_MODE=false`) |
|---|---|---|
| Data | Synthetic stations, staff, survivor and decoys are created; `LOAD_DEMO=true` loads the three-case story | Starts empty. Stations come from a CSV import, staff from invites |
| Sign-in | Codes shown on screen; demo staff without a passkey use an on-screen code | Survivors: code by text message (no provider connected yet, see below). Staff: password + passkey, always |
| Keys | Created as files in `KAVACH_KEYS_DIR` if not set | Must be set; the server will not start without them |
| Timers | Short (2 min to accept, 60 s reveals) | Real (2 h to accept, 30 min reveals) |
| Database role that skips row-level security | Warning | Server refuses to start |

`DEMO_MODE` defaults to on only when `DATABASE_URL` is not set (a local run). The older names `KAVACH_DEMO_MODE` and
`KAVACH_LOAD_DEMO` still work.

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | local Postgres in demo mode | What the API connects as. Use a role that does **not** own the tables (see below). `postgres://` URLs are accepted. |
| `MIGRATION_DATABASE_URL` | `DATABASE_URL` | The table owner. Runs the migrations at every start-up and grants the app's role what it needs. |
| `KAVACH_VAULT_KEY` | none | Base64 of 32 random bytes. Encrypts every identity field and file. Lose it and the data is gone; change it and old data cannot be read. |
| `KAVACH_LOOKUP_KEY` | none | Base64 of 32 random bytes. Keyed hash used to find a survivor by phone number without storing the number. |
| `KAVACH_EVIDENCE_KEY` | none | Base64 of 32 random bytes. Encrypts camera evidence (stills and clips). Separate from the vault key. |
| `EVIDENCE_RETENTION_DAYS` | `30` | Camera evidence is deleted this many days after capture unless the Cyber Cell holds it. Fractions allowed. |
| `PUBLIC_URL` | `http://localhost:5173` | Used to print invite links, and the default passkey site. |
| `WEBAUTHN_RP_ID` | host name of `PUBLIC_URL` | The site passkeys belong to. A host name, never an IP address. Changing it makes every passkey stop working. |
| `WEBAUTHN_ORIGINS` | `PUBLIC_URL` | Comma-separated exact addresses the app is opened at. |
| `BOOTSTRAP_TOKEN` | none | At least 24 characters. While no security admin exists, `<PUBLIC_URL>/invite/<token>` creates the first one (valid 24 h). Remove it afterwards. |
| `INVITE_TTL_HOURS` | `72` | How long a staff invite link works. |
| `SMS_PROVIDER` | `demo` in demo mode, empty otherwise | Only `demo` exists so far (code shown on screen, demo mode only). |
| `OTP_SENDS_PER_HOUR` | `5` | Sign-in codes per phone number per hour. |
| `OCR_PROVIDER` | empty (off) | `google` offers survivors an optional "read it with Google Cloud Vision" box (better on handwriting). Off by default: pages are read on the device. When on, a page is sent to Google only if she ticks the box, which says so. |
| `GOOGLE_VISION_API_KEY` | empty | API key for Cloud Vision (needed with `OCR_PROVIDER=google`). Keep it in the host's secret settings, never in the repository. |
| `OCR_SERVER_PAGES_PER_HOUR` | `20` | Pages one person may send to the server reader per hour. |
| `TRANSLATION_PROVIDER` | empty (off) | `bhashini` lets officers translate Hindi and Kannada complaints to English. Only the de-identified text is sent. |
| `BHASHINI_USER_ID`, `BHASHINI_API_KEY` | empty | From Bhashini's ULCA portal, My Profile (see "English translation"). Secret settings only. |
| `BHASHINI_PIPELINE_ID` | `64392f96daac500b55c543cd` | Bhashini's translation pipeline. Bhashini's documentation does not state this id; confirm it in the ULCA portal. |
| `BHASHINI_CONFIG_URL` | Bhashini's pipeline config address | Change only if Bhashini moves it. |
| `OTP_TTL_SECONDS`, `OTP_MAX_ATTEMPTS` | `300`, `5` | Code lifetime and wrong tries. |
| `STAFF_SESSION_HOURS`, `SURVIVOR_SESSION_HOURS` | `8`, `1` | Session lengths. |
| `ACCEPT_WINDOW_SECONDS` | `120` demo / `7200` | Time an officer has to accept a case before it escalates. |
| `REVEAL_SECONDS` | `60` demo / `1800` | How long an approved identity reveal stays open. |
| `SWEEP_INTERVAL_SECONDS` | `5` demo / `30` | How often the accept-deadline sweeper runs (0 = only when police screens load). |
| `AUTO_REASSIGN_AFTER_SECONDS` | `0` (off) | How long after a missed deadline a case moves by itself to the next eligible officer at the same station. |
| `ARGON2_MEMORY_KIB`, `ARGON2_TIME_COST` | `65536`, `3` | Password hashing cost. Lower only for tests. |
| `KAVACH_FRONTEND_DIST` | `frontend/dist` | The built web app the API serves. |

Generate a key:

```bash
python -c "import os, base64; print(base64.b64encode(os.urandom(32)).decode())"
```

Keep both keys in a password manager or secret store as well as in the host's settings. A database backup is useless
without them, and that is the point: store them apart from the backups.

## The database

PostgreSQL 16 or newer. The schema is in `backend/alembic/versions/`; migrations run by themselves at start-up
(several servers starting at once wait for each other).

**Two roles.** The owner role creates the tables. The app role can read and write rows, but cannot change the schema
and can only add to the audit log, never edit or delete it. Row-level security (migration 0002) then hides every case
a person may not see: an officer sees only cases assigned to her, a supervisor only her station's, and the security
admin no case data at all. The policies bind the owner too, so a single-role setup is still protected, but two roles is
the intended setup.

### Neon (recommended free host)

1. Create a project (region: Singapore, closest to India). Neon gives you an owner role, e.g. `neondb_owner`.
2. In the SQL editor, create the app role:
   ```sql
   CREATE ROLE kavach_app LOGIN PASSWORD '<a long random password>' NOSUPERUSER NOBYPASSRLS;
   GRANT CONNECT ON DATABASE neondb TO kavach_app;
   ```
3. Set `MIGRATION_DATABASE_URL` to the owner's connection string and `DATABASE_URL` to the same string with
   `kavach_app` and its password. Keep `?sslmode=require`.
4. Deploy. The first start creates the tables and grants `kavach_app` its rights.

Render's own free Postgres is deleted after 30 days, so it is not used.

### Local

```bash
docker compose up -d db
```

Postgres on port 5433 with the roles `kavach_owner` and `kavach_app`, a `kavach` database for development and
`kavach_test` for the tests. The passwords in `docker-compose.yml` and `backend/db/init/` exist only in that local
container. After changing `backend/db/init`, run `docker compose down -v` first (this wipes local data).

## Setting up a real deployment

1. Set `DEMO_MODE=false`, the two database URLs, the three keys (`KAVACH_VAULT_KEY`, `KAVACH_LOOKUP_KEY`,
   `KAVACH_EVIDENCE_KEY`), `PUBLIC_URL` and `BOOTSTRAP_TOKEN`. Generate each key with
   `python -c "import base64, os; print(base64.b64encode(os.urandom(32)).decode())"` and keep a copy offline.
2. Import the stations (from a shell with the same settings):
   ```bash
   cd backend
   python -m app.accounts import-stations stations.csv
   ```
   CSV columns: `id,name,city,city_code,pin_prefixes`, e.g. `BLR-S,Bengaluru South Police Station,Bengaluru,BLR,560;561`.
   Every station gets a decoy case automatically. Without a shell (Render free), run it from your own machine with the
   production `DATABASE_URL`, `MIGRATION_DATABASE_URL` and keys set for that one command.
3. Open `<PUBLIC_URL>/invite/<BOOTSTRAP_TOKEN>` and create the first security admin, then remove `BOOTSTRAP_TOKEN`.
   Or: `python -m app.accounts bootstrap "Full Name"` prints a one-time link.
4. That admin invites everyone else from Security > Accounts.

## Accept deadline

Every assigned case must be accepted within `ACCEPT_WINDOW_SECONDS`. A sweeper (a background thread, and every police
screen load) checks the database for overdue cases. Each overdue case is escalated once, even with several servers.
The miss is recorded, the station supervisor sees the case under Allocation > "Not accepted in time", and the Cyber
Cell gets a "Case not accepted" alert (high for a child or urgent case; case number and officer only). The officer can
still accept late until the case is reassigned. Reassignment never offers an officer who already let that case time
out. With `AUTO_REASSIGN_AFTER_SECONDS` set, the case moves on its own to the next eligible officer at the same station;
if there is none, it stays in the queue.

## Passkeys

Staff sign in with a password and a passkey: the phone or laptop's own fingerprint, face or PIN (a platform passkey;
user verification is required). The passkey is set up while accepting the invite, and the account exists only once
that succeeds. The signature counter must rise at every sign-in; if it goes backwards (a copied passkey) the sign-in is
refused and the security admin gets a high "Passkey refused" alert. Passkeys that sync between devices (iCloud,
Google Password Manager) report a counter of 0, which is allowed.

**Lost or new device:** Security > Accounts > "New device link". The link (24 hours, once) sets up a passkey on the
new device, removes the old passkeys and ends open sessions. Confirm who is asking before sending it.

**Set-up:** passkeys need HTTPS (or `localhost`) and a real host name. `WEBAUTHN_RP_ID` is that host name (for
example `kavach-7d8m.onrender.com`); `WEBAUTHN_ORIGINS` lists the exact addresses staff open, with `https://`. Moving
to another domain later means every officer sets up a new passkey (use "New device link"), so choose the final
domain before inviting staff.

**Demo mode:** the demo staff have no passkey and keep the on-screen code; signed-in staff can add one
(`POST /api/auth/passkeys`), after which only the passkey works. The honey account never has one. Tests use a software
authenticator (`backend/tests/soft_authenticator.py`) and the browser checks use Chrome's virtual authenticator.

## Camera evidence and retention

When the camera guard sees a phone, tablet, camera or binoculars, the officer's browser sends the peak still (JPEG)
and a short clip (WebM, 5 s before to about 3 s after, at most 10 s, 320x240, no sound). They are encrypted with
`KAVACH_EVIDENCE_KEY` and only the Cyber Cell can view them; to everyone else they do not exist.

- **Retention:** deleted `EVIDENCE_RETENTION_DAYS` days after capture (default 30) by the background sweeper. The
  files are wiped and the record keeps only that it existed and when it was deleted (audit `evidence_deleted`).
- **Hold:** the Cyber Cell can hold an item (an investigation, a complaint); held items are never deleted until
  released. Holding and releasing are audit-logged.
- **Missing uploads:** a detection whose files never arrive within 5 minutes is marked "missing"; the alert stays.
- **Policy:** the retention period and capturing staff on camera need **legal and policy sign-off** (data protection,
  staff consent, notice) before real use. Staff are told on the camera screen that evidence is captured on detection.

## Reading complaint pages (OCR)

| Option | Setting | Where the page goes | Notes |
|---|---|---|---|
| On the device (default) | nothing | Nowhere: read in the browser with tesseract.js | Engine and language data download from a public CDN at first use. Good on print, weak on handwriting. |
| Google Cloud Vision (optional) | `OCR_PROVIDER=google`, `GOOGLE_VISION_API_KEY` | To Google, page by page, only if she ticks the box that says so | Better on handwriting. Paid per page after a free tier; `OCR_SERVER_PAGES_PER_HOUR` limits each person. Kavach keeps nothing from this step; each use is audit-logged without content. **Not measured yet**: needs a key. |

To switch Google on: create a Google Cloud project, enable the Cloud Vision API, create an API key restricted to that
API (and to the server's address if possible), and set both settings in the host's secret settings. Whether pages from
survivors may go to Google at all is a policy decision for the deploying agency.

Whatever reads the page, the original photo, scan or PDF is sealed in the vault, and the survivor checks the report on
one screen before sending. What she changes from the reader's version is recorded: values sealed in the vault, field
names in the audit log and on the case.

## English translation (Bhashini)

Officers can translate a Hindi or Kannada complaint to English from the case sheet ("Translate to English"). It is
off unless `TRANSLATION_PROVIDER=bhashini` and both Bhashini settings are set.

- **What is sent:** only the account, place and accused description as police already see them: her name, phone,
  address and other identity are replaced by tokens before anything leaves the server, and the tokens travel as
  neutral markers. Nothing from the vault is sent.
- **What the officer sees:** English by default once translated, labelled "machine translation from Hindi by
  Bhashini", with one click back to the original wording. The original stays the record. If the translator drops a
  marker, the officer is told to read the original for those parts.
- **Stored:** the English text is kept on the case (it is de-identified, like the text police see), so Bhashini is
  called once per case. Each translation is audit-logged with the language and length, not the text.
- **Getting keys:** register at `https://bhashini.gov.in/ulca/user/register`, verify the email, log in, open My
  Profile, and Generate a key (app name in lower case). The user ID and API key are both shown there.
- **Terms:** Bhashini's documentation says its API keys are for proof-of-concept use; production use, or charging users,
  needs an agreement with the Bhashini team (contact via the Bhashini site). Arrange this before real use.
- **Reviewing without keys:** `node e2e/bhashini-standin.mjs` (from `frontend/`) runs the API on port 8000 with
  translation on, against a stand-in on this machine. The stand-in does not translate: its text starts
  "[Stand-in, not a translation]", and the case sheet names the provider "Bhashini stand-in".
- **Not measured:** the adapter follows Bhashini's documented pipeline API and is tested against a stand-in, but has
  not been called against the real service (it needs keys). Translation quality on these complaints is unmeasured.

## Demo-mode behaviour at a glance

- Synthetic data only: stations, staff, a survivor (`9000000001`), decoy cases, a honey account; `LOAD_DEMO=true` adds
  the three-case story.
- Sign-in codes appear on screen; demo staff without a passkey use an on-screen code.
- Short timers: 2 minutes to accept, 60-second reveals.
- Missing keys are created as files in `KAVACH_KEYS_DIR` (never committed).
- Demo-only helpers: "Sample page" buttons, "Fill sample details", the simulated phone detection, and test hooks the
  browser checks use. None of these exist outside demo mode.

## Not done yet

- **Text messages.** No SMS provider is connected. Outside demo mode survivors are told to call the helpline. Twilio
  or MSG91 plug into `backend/app/sms.py`; either needs DLT registration of the sender ID and message template in India.
- **Device detection on real devices** has not been measured (only the simulated detection and the model's published
  accuracy).
- **Handwriting.** On-device reading of handwriting is weak; the Google option has not been measured.
- **Translation against the real Bhashini service** has not been tried (needs keys and, for production, an
  agreement with Bhashini).
- **Viewing corrections.** What a survivor corrected is sealed in the vault, but there is no screen to read the values
  yet; officers see only which fields she corrected.
