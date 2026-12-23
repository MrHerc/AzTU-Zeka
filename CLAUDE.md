# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Zəka — "AzTU Rəqəmsal Kampus": a digital campus portal demo (v0.3) for Azerbaijan Technical University. AI tutor grounded in
lecture materials, campus assistant, messages and class conversations with office hours, Test studio, 13 e-services with QR-verified documents, attendance/grades, news, teacher
AI Academy, support desk, leadership dashboard. Five roles: `student`, `teacher`, `office`, `leader`, `admin`.

Zero runtime dependencies by design: Python 3.10+ standard library only, vanilla ES-module JS, no build step.
Zəka Radar (`backend/zeka/legacy/radar.py`, `backend/zeka/legacy/r_radar.py`) adds explainable early warning with teacher support plans.
It is being turned from a demo into a product sold to universities — see "Product direction" below before adding features.

## Commands

```bash
python backend/run.py --port 5070                 # start (http://127.0.0.1:5070); seeds data/campus.db on first run
python backend/run.py --reset                     # wipe and re-seed the demo database
python backend/run.py --workers 4                 # N processes on one port (Linux/macOS, SO_REUSEPORT); /healthz names the worker
ZEKA_MODE=prod ZEKA_PROXY_HOPS=1 python backend/run.py --host 0.0.0.0 --public-url https://host   # real deployment
python backend/manage.py status | migrate | create-admin --username U --name "Full Name"   # schema and first admin
python backend/manage.py import --kind users --source old-sis --file F.csv [--dry-run] [--prefer source]   # Task 16
python backend/manage.py import --kind attendance|attendance-opening|grades --as-of D ... | --kind results | --kind status-events --by USER   # Task 38
python tools/etl/run.py --mapping content/mappings/SRC.json --dir EXPORT --wave 0 --as-of D --by USER [--dry-run]   # a wave's ETL (Task 38)
python backend/manage.py reconcile --wave 0 --source SRC --dir data/migration/SRC-wave0 [--out report.json]   # Task 38
python backend/manage.py activation-codes --faculty CODE --out codes.csv   # one-time student codes for a dean's office
python backend/manage.py export --kind grades|attendance|oneroster|registry|status-changes [--since ISO] [--out F]   # Task 37
python backend/manage.py export --kind timetable [--term T] [--version V] [--out F]   # a term's rows in force or a builder version's placements (Task 48)
python backend/manage.py jobs status | run          # periodic jobs (Task 36): each job's last run; run what is due now
python backend/manage.py push-key [--rotate] | push-test --user U   # Task 50: the VAPID key's fingerprint or a new key; a fixed test push
python backend/manage.py exam-verify ID [--root HEX]  # an exam's hash chain, frozen answers and scores (Task 30)
python backend/manage.py integrity-check [--json] [--root HEX] [--backup SET]   # the grade ledger's 7 checks, read-only: 0 clean, 1 findings, 2 no database or key (Task 49)
python backend/manage.py integrity-restore --by USER --reason "..."   # record a restore from backup in the ledger (docs/runbooks/integrity.md)
python backend/manage.py import-routes --building EK --nodes N.csv --edges E.csv   # a building's route graph (Task 31)
python backend/manage.py messaging-extract --report ID --by USER --reason "..." --out F.json   # an incident's messages (docs/runbooks/messaging-moderation.md)
python backend/manage.py forma3-check FILE.xlsx [--json]   # a department's Forma №3 before upload: controls, counts, conflicts by cell (Task 47)
python backend/manage.py import-framework --file content/frameworks/nice-components-2.2.0.json   # NICE as NIST published it; prints file/database counts per kind; a re-run changes nothing (Task 24)
python backend/manage.py timetable-replay --version V   # a builder run's stored input and seed solved again: exit 0 same, 1 differs (each meeting), 2 no such version; audited (Task 48)
python tests/fixtures/make_fixtures.py            # rewrites the synthetic Forma №3 and 10k-user fixtures

python -m pip install -r requirements-dev.txt     # dev tools only: pytest, ruff, mypy (the app has no runtime deps)
python -m pytest -q                               # 5009 tests, about 30 min; uses a temp database, never touches data/
python -m pytest tests/unit/test_engine_quiz.py::test_name -q     # a single test
ruff check . && mypy                              # lint and type check (config in pyproject.toml)
for f in frontend/js/*.js; do node --check "$f"; done
npm ci --prefix tests/e2e                         # axe-core and Playwright for the browser checks (test_a11y.py and the e2e wrappers skip without them)
python tools/loadtest.py --scenario read --users 300 --seconds 30 --dataset faculty [--workers 4]   # docs/perf/baseline.md
python tools/loadtest.py --scenario exam --users 300 --seconds 300 --dataset faculty [--burst]      # Task 27: lost answers must be 0
python tools/loadtest.py --scenario chat --users 300 --seconds 300 --dataset faculty      # Task 52: 5xx, 503, lost and doubled messages must be 0
python tools/queryplan.py --dataset university    # full scans of tables > 1 000 rows on the read routes and the timetable builder's (must be none)
python tools/eval_assistant.py tests/eval/assistant_az.jsonl   # campus assistant: 50 questions, at least 45 right (Task 32)
python tools/eval_tutor.py tests/eval/tutor_az.jsonl [--json] # AI tutor on the offline engine: 94 cases, thresholds in the tool, exit 1 on a broken one (Task 51)
python tools/eval_content.py tests/eval/content_az.jsonl    # teaching documents' offline drafts: sources, gaps, citations word for word, exit 1 on a broken threshold (Task 53)
python tools/ttbench.py --units 1250 [--groups 300 --teachers 90 --rooms 60 --iters 50000]   # timetable solver timings (Task 48, docs/perf/timetable.md)
python backend/manage.py jobs run                  # also one chunk of the oldest queued timetable builder run (job timetable.work, every 30 s; pages /admin/timetable/build, /dept/timetable, /office/timetable, /teacher/availability) and, daily, timetable.health

python tools/i18n.py lint                 # user-visible strings not wrapped for translation (77 known: official documents are Azerbaijani)
python tools/i18n.py extract              # refresh i18n/source/*, write untranslated keys to i18n/todo/*.json
python tools/i18n.py build                # i18n/{en,ru}/*.json -> frontend/locales/*.json + backend/zeka/core/locales/*.json
python tools/i18n.py stats                # coverage per language (must stay 100%)
python tools/i18n.py rename MAP.json [--apply]   # rewrite Azerbaijani keys {old: new} in code, content, tests and en/ru (dry run by default)

docker compose -f infra/compose.demo.yml up --build            # demo container (loopback only, resets data on every start)
powershell -File infra\windows\zeka-server.ps1 -Domain D [-Install]   # demo on a Windows PC behind a Cloudflare Tunnel, own access code (docs/runbooks/windows-server.md)
docker compose -f infra/compose.yml up -d --build              # prod: Caddy (TLS) + app, infra/.env, docs/runbooks/deploy.md
infra/backup.sh && infra/restore.sh backups/latest.enc /tmp/restore-test   # encrypted backup, docs/runbooks/backup.md
```

Tests: `tests/unit/` (pure logic), `tests/integration/` (real HTTP server on a temp database; `test_security_review.py`
and `test_radar.py` hold the checks ported from the old self-test), `tests/migration/`, `tests/load/` (query plans on the
university dataset). The suite sets `ZEKA_TX_GUARD=1`: a request that holds the write lock (from its `BEGIN IMMEDIATE` or first write to the commit) for more than 200 ms
of its handler thread's CPU time, or 1 s of wall time, fails its test (`TX_GUARD_EXEMPT` in `legacy/common.py` lists the few exempt routes). CI: `.github/workflows/ci.yml` (lint, types, JS syntax,
i18n catalogue, pytest on Python 3.10–3.13 and Windows) and `security.yml` (gitleaks, pip-audit, bandit).

Settings come from the environment: `ZEKA_MODE` (`demo` default, `prod`; `backend/zeka/core/config.py`), `ZEKA_TZ`
(default `Asia/Baku`; `backend/zeka/core/clock.py`), `ZEKA_DATA` (database and uploads, default `data/`), `ZEKA_WORKERS`,
`ZEKA_HANDLERS`/`ZEKA_SLOW`/`ZEKA_QUEUE_WAIT` (the handler gate in `backend/zeka/core/web.py`), `ZEKA_JOBS` (`0` turns the
periodic job runner off) and `ZEKA_JOBS_DELAY` (seconds before its first cycle, default 15) and, in
`backend/zeka/core/security.py`, `ZEKA_ACCESS_CODE`, `ZEKA_ALLOW_OPEN_DEMO`,
`ZEKA_PROXY_HOPS`, `ZEKA_ACCESS_LOG`; `ZEKA_SECURITY_CONTACT` and `ZEKA_SECURITY_EXPIRES` (the `/.well-known/security.txt` contact and its review date, Task 41); in `backend/zeka/core/mail.py`, `ZEKA_SMTP_HOST/PORT/TLS/USER/PASSWORD/FROM`
(Task 36: without a host nothing is e-mailed). `config.json` (git-ignored, copy from `config.example.json`) or the
`AZTU_LLM_PROVIDER/BASE_URL/API_KEY/MODEL` env vars switch the AI from the offline engine to a real LLM; in prod only
together with `ZEKA_EXTERNAL_LLM=1` (Task 49, SA-36: off at launch), or `ZEKA_LLM_LOCAL=1` for a model on the university's
own network (every address private; Task 51, `docs/runbooks/ai.md`); the administrator's switch and budget come on top. Task 49: `ZEKA_INTEGRITY_KEY_FILE` (the grade ledger's
key, `kid:hex` lines, outside `ZEKA_DATA`; the demo makes `data/integrity.key`, prod refuses it), `ZEKA_INTEGRITY_SINK` and
`ZEKA_AUDIT_SINK` (outside append-only folders of the daily roots and the audit export), `ZEKA_AUDIT_SYSLOG` (`host:port`).

## Architecture

**Request path.** `backend/run.py` → `backend/zeka/core/web.py` (hand-written HTTP server on `http.server`, regex `Router`, `Request`/`Response`,
security headers) → `before()` in `backend/zeka/legacy/common.py` (opens a SQLite connection per request, resolves the session from the
`zeka_sid` cookie only (the database keeps its SHA-256; idle/absolute limits per role), enforces `roles=`/`auth=` from the route decorator) → handler → `after()`
(commit on success, rollback on exception). Handlers return a `dict`/`list`; the dispatcher runs `i18n.localize()` over it
and serialises JSON. Raise `HTTPError(status, "Azerbaijani message")` for errors. At most `ZEKA_HANDLERS` (2) handlers run at
once per process (`slow=True` routes, which wait on the network, have their own 4 slots); a request that waits longer than
`ZEKA_QUEUE_WAIT` gets 503 + `Retry-After`. With `--workers N` the supervisor runs `store.init()` (migrations, seed, one
search-index build), freezes the heap (`gc.freeze()`) and forks; workers share the index pages and restarted ones only
apply the change log. The supervisor also forks the periodic job runner (`backend/zeka/core/jobs.py`; the jobs
register in `backend/zeka/legacy/periodic.py`) and restarts it like a worker; a single process forks it once (`fork_runner`: as a thread it took the handlers' GIL; Windows keeps the thread). One
runner works at a time (a lease row), each run is a `job_runs` row.

**Routes** live in `backend/zeka/legacy/r_*.py`, one module per domain, registered by import order in `backend/zeka/legacy/routes.py`
(`r_core` auth/profile/files, `r_learning` courses/tutor/campus/quizzes/teacher, `r_services` requests/documents,
`r_news`, `r_academy` academy/tools/syllabus, `r_admin`, `r_support`). Declare with
`@R("POST", "/api/x/{id:int}", roles=("teacher",))`. Role checks are on the decorator; object-level checks are explicit
helpers per handler (`course_access`, `_req_for`, `_ticket_for`, `file_access`) — every new handler that takes an id needs one.

**Storage.** The schema is `backend/migrations/*.sql` (42 tables in `0001_baseline.sql`, no foreign keys, JSON in TEXT columns
read with `J()`), applied by `backend/zeka/core/migrate.py` with a backup first. `backend/zeka/legacy/store.py` has the helpers
`row/rows/setting/audit/notify`, `seed_catalog()` (product content, also in prod) and `seed()` (all demo data from
`content/*.json|md`, deterministic, `random.Random(42)`). Uploads are content-addressed under `data/uploads/<sha256>.bin`.

**AI.** `backend/zeka/legacy/engine.py` = Azerbaijani-aware tokeniser/stemmer, in-process BM25 indexes (`INDEX["chunks"|"campus"|"questions"]`,
rebuilt at start), PII masking, rule-based question generation and grading, and the hybrid retrieval of Task 51 (`retrieve`);
the LLM client is `modules/ai/provider.py` (OpenAI-compatible / Azure / Anthropic), `engine.llm_chat` its thin pass-through. Code that changes a chunk, KB entry or question calls `store.log_index()`;
every request runs `store.sync_indexes()` (one indexed `MAX(seq)` when nothing changed), so all workers see the change. `backend/zeka/legacy/tutor.py` composes answers: every answer must cite a retrieved
chunk; Socratic mode must not give final answers; the LLM path falls back to the offline engine on any failure.

**Documents.** `backend/zeka/legacy/docs.py` renders official documents as server-side HTML with an inline SVG QR (`backend/zeka/legacy/qr.py`, own encoder);
`/verify/{code}` is the public verification page. A stored payload has a version: `r_services._stored` gives a
version 1 the defaults it was printed with; a version 2 never holds an invented value (a new document is refused by name). One-time view keys for `/doc`, `/syllabus`, `/api/files` are rows in
`doc_keys`, taken with `DELETE … RETURNING` so exactly one request in any worker can use a key.

**Frontend.** `frontend/index.html` loads `frontend/js/main.js`, which imports every feature module; each module registers hash
routes with `route("/path/:id", handler)` from `core.js`. `core.js` has the escaping `html` tagged template (use `raw()` only
for trusted markup), `api.get/post/put/del`, modal/toast helpers and the Markdown renderer. `shell.js` owns per-role
navigation (`NAV`, `BOTTOM`, `QUICK`) — a new page needs a `route()` plus a `NAV` entry. CSS: `app.css` design tokens +
one `m-*.css` per module, linked in `index.html`.

**i18n is structural, not cosmetic.** The Azerbaijani source string is the key everywhere; new source text follows
`i18n/STYLE.md` and the glossary in `i18n/BRIEF.md`. JS: `t("… {x} …", { x })`.
Python: `S(text, lang)` for one language, `T3(text, **p)` / `E(...)` for an all-languages dict that `localize()` resolves in
the response, `S_()` as an extraction marker. Any new user-visible string must be wrapped, then `extract` → translate into
`i18n/en|ru/*.json` (rules in `i18n/BRIEF.md`) → `build`. Generated catalogs (`frontend/locales`, `backend/zeka/core/locales`) are committed.
Editing an existing Azerbaijani string changes its key and silently drops its translations: use `tools/i18n.py rename`,
which moves them, and give a seeded text already in databases a migration (`0463`, `0464`: a column changes only while it
holds the old seeded text). A parameter taken from a file or typed by a person is `i18n.Lit(...)` (shown as written, never
translated, as a parameter or as a bare value of a response); a date in a message is `i18n.date3(d)` (each language's format). One key means one sense: split a key
rather than share it between, say, a load type and a tip label.

## Things that will bite you

- **Line endings.** `.gitattributes` keeps every text file LF; `.bat`/`.cmd`/`.ps1` are CRLF. Do not commit CRLF elsewhere.
- **Layers.** `backend/zeka/core/` must not import `legacy/` or `modules/`; `modules/*/domain.py` has no I/O
  (`tests/unit/test_layers.py`). Web URLs stay `/static/...` although the files live in `frontend/`.
- **Handlers read input through `req.body` typed accessors** (`body.str`, `body.int`, `body.obj`); a body that a handler
  does not read closes the connection. Malformed input must end as a translated 400, never a 500.
- **Two ways in.** Demo mode keeps the password-less role login (a reachable host needs `ZEKA_ALLOW_OPEN_DEMO=1`;
  anyone with `ZEKA_ACCESS_CODE` can take any role). `ZEKA_MODE=prod` has no demo routes (`@R(..., demo=True)`), never
  seeds people or deletes the database, and signs in with passwords: `backend/zeka/modules/identity/` (scrypt, NIST
  policy, throttling per account and client in `login_blocks`, temporary passwords with `must_change`). A refused
  sign-in is *returned* as a 401/429 response, not raised, so the failure count commits. `manage.py create-admin` prints
  a temporary password. Sessions (Task 11): cookie only, SHA-256 in `sessions.id_hash`, `rotate_session()` after a privilege
  change, `_own_commit()` for bookkeeping writes in `before()` so a request stays a reader.
- **Schema changes go through `backend/migrations/NNNN_name.sql`** (number = task × 10, a second file of the same task takes
  the next number, e.g. `0071`); never edit an applied file: the server refuses to start on a changed checksum.
- **A write that depends on a read (races audit, 2026-12-22).** Take the lock first: `store.begin(c)` (or the module's
  `repo.lock`/`begin`), then read what is checked or merged; `begin` in an open transaction does nothing, so a value read
  before it is still old. A rate limiter called after it takes `conn=c`, or it waits for its own request. Slow work
  (scrypt, a model) comes before the lock. A new such route gets a test in `tests/integration/test_races_*.py`
  (`at_once()` in `racing.py`; `meanwhile()` for a fixed order). A student's attempt at a test counts from its start: its answers are
  kept on the server (`PUT /api/attempts/{id}/answers`, never in the browser), every page shares them, and the job
  `quiz.finish` grades an attempt nobody submitted.
- **A request's connection is kept (Task 49, I-31).** `before()` takes one with `store.take()`, `after()` gives it back
  (`store.give`: rolled back if needed, trace callback cleared, at most 8 kept per process); `store.init` drains them. A
  test or tool that traces a request's SQL patches `store.take`, not `store.connect` (a kept connection would not carry its
  callback); `total_changes` counts from earlier requests, so compare with the value taken at the start.
- **Process memory is per worker.** State that must hold across `--workers` lives in the database: one-time keys (`doc_keys`),
  named rate limiters (`security.LIMITS` → `rate_hits`, own short transaction), search-index changes (`index_changes`).
- **Every route is in `tests/security/matrix.json`** (who may call it, demo, slow, `perm`, `audit_read`). A new or changed
  route fails `tests/security/test_authz_matrix.py` until you run `python tests/security/test_authz_matrix.py` and review
  the diff. Roles and permissions: `backend/zeka/core/perms.py`; `@R(..., perm="roles.grant")` instead of `roles=`.
  A person has a primary role (`users.role`) plus `role_grants` with a scope; a session acts in one (`sessions.role`).
- **Exam sessions (Task 27).** A session with `sessions.scope='exam:{id}'` reaches only `@R(..., scope="exam")` routes of
  that exam, and those routes refuse every other session (`_exam_scope()` in `legacy/common.py`). A new exam-page route
  needs `scope="exam"`; a refusal that must leave an exam event is returned as a 403 response, not raised.
  Task 29 adds the exam's network list to every such request (`exam.service.check_request`, committed before the 403)
  and the proctor board (`/proctor`, `frontend/js/proctor.js`, polled every 5 s).
- **Exam log (Task 30, Checkpoint D).** `exam_events` is a hash chain and append-only (triggers in `0301`): a test that
  tampers with it drops and re-creates the triggers (`tamper()` in `tests/integration/test_exam_verify.py`). Every exam
  state change calls `repo.lock(c)` (`BEGIN IMMEDIATE`) before it reads the state it checks.
- **Modules call each other's `service.py`, never their `repo.py`** (`tests/unit/test_layers.py`, Checkpoint E); from
  `legacy/` too. A provider without the function gets a one-line pass-through in its service.
- **E-service steps (Task 46).** Each step of a request type has one role (`request_types.step_roles`); only that role,
  within its scope (`legacy/common.covers`), acts on it; admin never; `issue` only on the last step. The last step runs
  the type's `effect` (`r_services.EFFECTS`); `effect = none` answers with the factual template. A type is offered only
  when `enabled` (prod: 0 until the administrator opens it). Request types in prod come from `0461` and `0466`, not the seed.
  `schedule_change` (2026-12-04) is filed only by the group's monitor (`study_groups.monitor_user_id`, set by the
  dean's office) for a row of the group's timetable; its issue needs the written decision, which is its answer.
- **Forum privacy (Checkpoint E).** A question forwarded from the tutor is a private topic (`teacher_questions.private`):
  its author and the course's teachers only, and an anonymous one hides the name from the teacher too.
- **Outbound HTTP (webhooks).** `integration/webhooks.py` follows no redirects, refuses non-public addresses in prod at
  send time, and catches every exception per delivery; a new outbound call copies that, never `urllib.request.urlopen`.
- **Migration (Task 38).** The old system's journal records, final grades and status orders are import kinds
  (`attendance`, `results`, `status-events`) written by `modules/migration/loaders.py` through the owning module's
  service. A writing import refuses while an exam is open (`--force`, audited) and a file over 199 999 rows
  (`tools/etl/run.py` splits). `manage.py reconcile` re-reads the wave's logged files (`migration_files`) as a dry run.
- **Forma №3 (Task 47).** `integration/forma3.py` is pure: `read(sheets) -> Form` (posts, units, load lines, links, notes,
  conflicts, controls T1–T6); the rules and their ids are `docs/forms/forma-3.md`. A re-import lists the earlier units
  this file no longer applies (`stale`) and, on apply, sets those of a blocked or vanished post inactive (Checkpoint F). A semester is the columns between the
  `Cəmi` columns, a unit is a valued top-left contact cell and its groups are the rows its merge covers; nothing is read
  from a sheet's name or a row's position. The import applies only posts that pass T1–T3 with no blocking conflict;
  every non-empty cell must end somewhere (`Form.unclassified == 0`). The departments' real files hold staff names and
  never enter the repository: tests use `tests/fixtures/make_fixtures.py`, places are named by cell ref only.
- **Frameworks (Task 24).** A framework file in `content/frameworks/` is the publisher's file byte for byte: never
  edited, reformatted or re-saved (`-text` in `.gitattributes`); its source and SHA-256 are in that folder's README.
  `syllabus/frameworks.KNOWN` holds the hash of each known version: a changed copy of it is refused; a version not in
  `KNOWN` imports as unverified (no source address, never the default). A new version is a new file and a new row;
  the old version, its items and the outcome maps stay readable. A submitted syllabus version keeps its own tags
  (`syllabus_versions.tags`): the printed and published syllabus and the coverage report read those, never the
  working map. Bloom and EQF are built in (`BUILTIN`), written at every start, prod too.
- **Syllabus copy, prerequisites, exam defaults (2026-11-24).** A copy source is a published version only: the same
  code in an earlier term (`_earlier_offering`, which `published_for` also lets the author read: the read and the copy
  must agree; the owner's decision of 2026-11-24, SEC-8D5-1: a published syllabus is an open document, as in common practice) or a course the teacher teaches. A source version without
  frozen tags brings the working map only when the author may read that course. Prerequisites are `{"code"}` of the
  registry; old free text stays readable. A new exam's defaults are read live from the published version
  (`/api/courses/{id}/exam-defaults`), never stored; an exam title is 2–200 characters, like a component name. The
  approval queue answers `{items, total, page, pages}` with a constant number of queries per page.
- **Syllabus lifecycle (the syllabus program, 2026-12; `docs/plans/syllabus/`).**
  - *Steps and status.* draft → submitted → approved → published; `returned` goes back to the head teacher. Only the
    course's head teacher edits; every save is a new version. A step acts on the current version only, through a
    conditional `set_status` after `BEGIN IMMEDIATE`. Submitting a newer version turns an earlier submitted or
    approved, unpublished one `withdrawn` (a `withdraw` step; `store.init()` does it once for rows written before, `withdraw_superseded`). A newer
    draft does not hide the waiting version: the state's `pending_id`/`pending_actions` and the overview read it.
  - *Scope.* `syllabus.service.covers` (= `builder.scope_of`): a department head its grants or department; a dean's
    office its faculty; an academic office all, or its faculties with a scoped grant. Anything outside is 404.
  - *The gate (C2, `service.gate`).* It runs at submit and publish against today's university rules for the course's term
    (`journal.term_rules`: a term with a published score keeps the grading and attendance rules it froze, Task 49) and
    answers 409 with `checks.items`; the editor's checks and a publication read the same rules. Blocks: an outcome
    taught in no week, assessed by no component, a placeholder week topic, a broken university rule. Warnings: hours ≠
    credits × `tenant.syllabus.hours_per_credit`, an unmeasurable or double Bloom verb. Each item's `where` is a field
    path (`^[a-z_]+(\.\d+(\.[a-z_]+)?)?$`) the editor focuses.
    `tenant.syllabus` (`hours_per_credit` 1–60, `min_outcomes` 1–20, `min_literature` 0–50) changes through the admin
    route only, audited with the old and new value.
  - *Review notes (`syllabus_notes`, 0251).* The department head, dean's office and academic office write a note on a
    section (C1: a note, never an edit). Only the head teacher resolves one. A note on someone's own course tells
    nobody.
  - *Approval.* Optional `protocol_no`/`protocol_date` (0252), printed in the approval block. Approving one's own
    syllabus needs the protocol; nobody publishes a version they wrote. A publication over a recorded score needs
    `override` and a reason only when it changes the scheme or the limit (the queue's `override`): the audit
    `syllabus_publish_override` holds both schemes' SHA-256, and `journal.rescheme` (Task 49: the frozen scheme and the
    final grades follow, 409 `statement_closed` once a statement of the course is closed) runs only if the scheme changed.
  - *Publication.* It seals a `digest` and a 12-character Crockford `verify_code`. 0251's triggers keep a published
    version's text, tags, code and digest unchanged, 0253's its decision (tests lift them with `sylhelp.tamper`); the
    public check dates it by its `publish` step. A failed seal is audited (`syllabus_integrity`) and `ops.check` tells
    the admins. The staff are told; the enrolled students only when it replaces a published version with a note (C6).
    The AI policy is the tutor's ceiling: the teacher's own lock and narrower modes stay (`_tutor_after`).
  - *Print and check.* `/syllabus/{cid}` is an official document: Azerbaijani labels (C8), the QR to
    `/verify/syllabus/{code}` on the deployment's address, and the stamp «Elektron imza ilə təsdiqlənməyib» in prod
    («DEMO» in the demo). The check is public: status and metadata only, never the text or a person, behind
    `LIMITS["verify"]`.
  - *Batch drafts.* «Layihələri hazırla» queues a term's courses with no syllabus and answers how many get a draft and
    how many have nothing to draft from. The job `syllabus.drafts` (5 per 30 s) copies the same code's latest earlier
    published syllabus (C5), else the assistant's draft. The C4 minimums never refuse a batch draft (the gate names them
    at submission); a draft still refused is audited (`syllabus_draft_refused`). A course with nothing to draft from
    gets no draft. Either way its head is told once until they read it. Q-1: such a course's content mark (newest
    material, the code's newest earlier publication, the head) is kept in `syllabus_draft_waits` (0255); while it is
    unchanged no batch or import queues the course again and the overview shows it as `content` («Məzmun gözlənilir»).
    The person who started a batch is told its outcome when the job has worked it (setting `syllabus_draft_batches`).
- **Accessibility (Task 42).** A screen built since Checkpoint F is in `SCREENS` of `tests/integration/test_a11y.py`
  and `tests/e2e/a11y.js`: axe at 1280 and 390 px, light and dark, no violation of any impact (`EXCLUDED` is empty); the
  10 core pages allow none serious or critical. Dark-theme text colours are tokens checked to 4.5:1; a table that
  scrolls needs `tabindex="0"`, `role="region"` and a name. A closed menu gives the focus back to its button.
- **No full scans on hot paths.** A new read route or query on a growing table needs an index; `tests/load/test_query_plans.py`
  fails on a scan of a table with more than 1 000 rows in the read scenario.
- **Measured indicators (Task 39).** The leadership tiles and the accreditation evidence page (`/leader/evidence`) are
  queries in `modules/insight/` over real rows; a number that cannot be measured is not a tile. `after()` writes one
  `events` row for a signed-in request that changed rows, `start_session` one per sign-in, and a session's first request
  of a day one `visit` (kept 365 days). Targets are pilot constants in `insight/service.py`.
- **Personal data (Task 40).** Every column that holds a person is in `identity/repo.INVENTORY` (export condition and
  erase action: delete, keep or anonymise) and in `docs/privacy/data-inventory.md`; `tests/integration/test_privacy.py`
  fails on a new one until both list it. An external LLM is called only with a consent to the current text version
  (`identity/privacy.allowed`); retention periods are university settings purged by `retention.purge`.
- **Timetable solver (Task 48).** `modules/timetable/solver.py` is pure like a `domain.py` (no clock, no I/O, no
  repo; `test_layers.py`): ints only and `rng.random()` only, so one seed gives the same bytes on every Python (the
  golden signature in `tests/unit/test_tt_props.py` changes with any solver change: recompute it on purpose). Its state
  never holds a hard violation; `domain.check` is the independent checker and `domain.scorecard` must equal the
  solver's running cost. Week sets are bit masks (`domain.week_mask`/`week_text`: `all | odd | even | N[-M],...`).
- **Timetable builder (Task 48, slice 2).** `modules/timetable/builder.py` is the builder's service (no SQL: its SQL is
  in `repo.py`, `test_layers.py`), routes under `/api/timetable/build/{term}` and `/api/timetable/versions/{id}`.
  `scope_of()` gives what a role covers; every id outside it is 404. Settings and a term's plan need a university-wide
  scope (403 otherwise); a run or a base version must cover the version's stored scope (`_covers_scope`); a draft
  limited to named departments is visible only to a caller covering each, and a scorecard lists only the caller's
  units' problems. S10 counts the weeks a placement really holds (`domain.lost_weeks`: holidays, term edges). No request computes a term: runs (`precheck`,
  `solve`, `check`, `publish`) are `tt_runs` rows worked by the job `timetable.work` (30 s), one per term at a time.
  A move is checked live against its neighbourhood, then `bump_rev` (optimistic lock) inside one short write. A
  publication runs check → rows → drop → lessons → notify → done, each batch with its cursor in one transaction;
  while it runs, hand-written rows answer 409. A row a version published carries the version's effective date:
  `make_lessons` never makes its lessons earlier. Units with hand-written rows stay out of runs (no adoption yet) and
  their builder rows stay through a publication. A publication past its check never fails: an error retries from the
  stored step and cursor with the term locked. A run's error is stored as JSON in every language (`_err`), a titled
  and named problem list goes to `progress.problems`. The weekly schedule (`/api/schedule`) reads the week's lessons
  (`timetable.service.week_of`), never a row's current time alone.
- **Availability approval (2026-12-04).** The faculty's dean's office (`office`, `decide` route) approves or returns
  a teacher's grid (`0486`: `approved_at/by`, `return_note`); a department head and the academic office only read it; a
  change clears the approval. The syllabus page shows it as «Cədvəlim» (`/api/timetable/courses/{id}/mine`). AzTU's
  bell: 7 pairs of 80 min with 10-min breaks, shifts 1-4 and 5-7, a 6-min walk (`DEFAULT_TIMES`, `tenant.DEFAULTS`).
- **Timetable health and repair (Task 48, 2026-11-24).** `timetable.health` (daily) checks each open term's published
  version into `tt_versions.health` (`0485`) and tells each new problem once to the university-wide academic office
  only (`repo.timetable_office`); it waits while an exam is open. A run of kind `repair` drafts from the published version and its scope; it places
  only the weeks from today + notice days (`scope.from_week`), so its placements' weeks are future weeks: `publish_plan`
  compares a repair's weeks inside that mask only, or every row would count as changed and be re-notified. The page's
  `can_repair` (manages and covers the published scope) decides the button. A published version's hours report counts
  its lessons (`repo.unit_lessons`, term dates), not its placements; `lessons_differ` names a gap that is not rounding.
- **Time.** Use `store.now()` (naive Baku wall clock, `ZEKA_TZ`) or `clock.now()` (aware UTC); `datetime.now()` and
  `date.today()` fail lint outside `backend/zeka/core/clock.py`. `tests/conftest.py` anchors the suite's today at
  2026-11-19 10:00 Baku (the demo term is seeded around today); a test of another date patches `clock.now`, and a test
  never reads the real date. The demo also seeds the next term (`_seed_next_term`, 2027-Y on that date: 6 courses, 46
  units with needs, shifts, approved grids, no timetable row, no enrolment) for the builder demo (`docs/DEMO.md` §8):
  a query over all courses or units counts both terms. The demo's timetable settings come with `confirmed` =
  `publish_requires`; a test of the publish gate takes them back first (`test_tt_builder.py`).
  Without a tz database `clock.BAKU` stands in for Asia/Baku (equal to it from 1993 on) and `clock.zone()` raises for
  any other zone: never fall back to the host's time.
- **A job does not hold the write lock while it computes (2026-12-23, `docs/perf/task42.md`).** It computes, frees its large
  objects (in a function of their own, `radar._summary`), then writes; many writes go in small transactions, and the runner's
  connection (`jobs.Connection`) leaves the lock free for 20 ms after each commit.
- **Ops checks (2026-11-25).** `manage.py jobs check` runs from the host's cron in the app container: it reads the
  database as it is (no `store.init()`, migration or index build; exit 2 without a database). `ops.check` tells each
  problem once a day by its mark (`periodic.ops_marks`), a failed syllabus seal per version. Workflow actions are pinned to commit SHAs (`test_workflow_pins.py`).
- **Grade ledger (Task 49).** Every write to `grades`, `final_grades`, `attendance`, `attendance_opening` and
  `grade_changes` goes through `journal.service` (SQL in `journal/repo.py` only, `test_layers.py`; the demo seed is the one
  exception, before the ledger's genesis); each is a `grade_events` row chained by HMAC with the key (`core/ledger.py`).
  A test needs no key of its own: `store.init` makes the demo key in the temporary `ZEKA_DATA`. The ledger, statements,
  corrections, orders and snapshots are append-only or guarded by triggers (`0490`–`0492`): a test that writes behind the
  application drops and re-creates the table's triggers in one transaction (`behind()` in `test_statements.py`), and
  `integrity.check`'s `state` check then names the row. A closed statement's cells are locked (`grade_locks` + triggers):
  writes answer 403 `statement_closed`; only a correction (dean's office, then the academic office, a registered order)
  or a retake sheet reopens a cell, in the same transaction.
- **Seals (R1, R2, `0550`).** The ledger's key also signs `documents` rows (`store.SEALED_COLS`, a fixed list) and published
  syllabuses (`syllabus.service._sign`), and encrypts `users.totp_secret` (`ledger.seal`, bound to the user's id; a clear one
  is not read). A change of an issued document goes through `store.amend_document`, never a bare UPDATE: it signs again only a
  row that was intact. A test that writes a document or a secret behind the application calls `store.seal_document` or
  `staff_accounts.sealed`. Rows from before `0550` are signed once by `store.seal_registry`.
- **Administrator, scopes, step-up (Task 49).** The administrator reads the academic record and never writes it, and never
  holds an academic role (`0496`); a department head's or dean's office's grant names its scope. In prod a route marked
  `stepup=True` asks the second factor within 5 minutes (`matrix.json` column `stepup`; `test_authz_matrix.py` fails on
  an academic write route without it); four acts that cannot be undone also take the code in their own body
  (`common.confirm_code`). A staff account's way in, MFA reset and SSO link are a second administrator's approval
  (`identity/requests.py`); the direct route answers 409 `second_admin_required`.
- **Refused writes are traced (Task 49, I-28).** A raised 4xx (not 401 or 429) of a write to `TRACED_WRITES`
  (`legacy/common.py`) is an audit row `refused` with the request id, written after the rollback, at most
  `LIMITS["refusal_trace"]` a minute per person; a new attack test checks it with `traced()`
  (`tests/security/test_grade_integrity.py`). A root's line goes to the outside folder only after its act commits
  (`integrity.sink_roots`, claimed under the write lock). An out-of-scope id answers byte for byte like
  one that does not exist (SA-18, parametrised there).
- **The demo's integrity flows (Task 49, I-31).** `store.seed_integrity` runs after the ledger's genesis on a freshly
  seeded demo: the summer school before the demo term (code `YYYY-S`) with course ELM-2190 (group KM-25-1, teacher t00),
  its statement closed, two orders, a correction waiting for the academic office and two `after_close` alerts
  (`docs/DEMO.md` §10). The demo term stays unfrozen (no snapshot); a query over every course or the ledger counts it.
- **Classroom (Task 50, `modules/classwork`, push in `modules/comms`; `docs/plans/classroom/`).** A teacher reaches only
  their own units' students (`classwork.service.scope`, which is the journal's `unit_scope`: whose scores one writes);
  every list, count, reminder and thread reads `repo._audience`, one SQL condition (its `+u.role` keeps SQLite on the
  course's enrolments). A missing id and someone else's answer the same 404. A student's answer always goes through
  `domain.student_view`: score, feedback, rubric levels and their reason appear only once the work is returned (the
  export too). A score reaches the journal only through `journal.service` (ledger event, statement locks, step-up,
  limits: a refusal rolls classwork's write back). A draft or scheduled assignment (`published_at` NULL) is 404 to
  students everywhere and tells nobody until `classwork.publish` or «Dərc et». Work files come only by the raw upload
  `POST /api/classwork/files` (`filecheck.py`; served by `/api/classwork/files/{id}`, never `/api/files`, as an
  attachment marked «yoxlanılmayıb»). `submission_versions` and `submission_files` are append-only; each version has a
  receipt (`domain.receipt`) that the teacher's page recomputes. A due-time reminder goes once per student, tier and due
  time (`classwork_reminders`, `due_set_at`); a moved due time plans the tiers again. The similarity hint is the job
  `classwork.similarity` (files read in a limited child process, `textx.py`): never computed on a request, never in a
  student's or a department head's answer, and another class's student is not named. A rubric is frozen after the first
  score. The VAPID key is `data/vapid.json` (or `ZEKA_VAPID_PRIVATE`), never in the database; a changed key drops every
  subscription (`docs/runbooks/push.md`). The demo seeds its classwork through `classwork.service.seed_demo`
  (`content/classwork.json`), from `store.seed_classwork` after the ledger's genesis (its scores are ledger events): a
  test counting the demo teacher's work to check or the demo student's work counts those too.
- **Where the programs meet (merge audit, 2026-12-20, MRG-SEC-1..8).** A work's score and return are ledger events too
  (kind `work`, `ref` `submission#id`, `journal.work_events` from `classwork.service._ledger` at every grade, return,
  revision, the demo seed and the genesis's baseline of an upgraded database): `integrity.check`'s `state` replays them against `submissions`, so a score changed behind
  the application is a finding before a later total takes it in; a student's export and own ledger view leave them
  out (a score not returned yet). A regrade or revision that moves a published total needs the teacher's own reason
  (`reason`, a revision's note) by the journal's rule; a return writes the fixed one. A refusal raised inside another
  module's open write records itself after the rollback (`HTTPError.kept`: the limit's alert, the step-up question's
  audit row). A unit's groups, kind, subgroup, course or active flag changed once teaching began is the alert
  `unit_scope_changed` (directory screen and imports). A syllabus publication with the override over scores asks the
  second factor in prod. A push's title is the notice's own only for `comms.domain.PUSH_TITLE`, any other kind's
  name; a classwork grade notice names the course's code only (SA-28 by SA-37).
- **Messaging (Task 52, `modules/messaging`, migrations `0520`–`0524`; office hours in `modules/qa`, `0522`;
  `docs/plans/messaging/`).** The message table is `conversation_messages` (`messages` is the AI chats'). A direct
  conversation is a teacher and a student they teach (`classwork.service.teachers_of`/`teaches`, checked at every write
  in the session's role) or two members of staff by `domain.staff_pair`; no student↔student. A class conversation's
  members are computed at every request (enrolments, units), never stored; `channel_reads` holds only what a person did.
  An id outside the caller's reach answers the 404 of a missing one; the administrator and the leadership reach no
  messaging route, the academic office only the reports (`perm="messaging.moderate"`: a frozen copy opened with a
  reason, audited; beyond it only `manage.py messaging-extract`). No GET writes (a read mark is `POST …/read`, conditional);
  the poll, search and people limits are in memory (`security.MEMORY_ONLY`). A student taking an exam reaches nothing
  (`check_exam`). A message carries a client key (`UNIQUE(author_id, client_key)`): a repeat is the same message. Text
  never reaches a notice, an e-mail, a push, the AI index or an LLM; a class conversation's notices are one
  `channel_notices` row per message, told by the job `messaging.notify`. Uploads go through classwork's checks
  (`purpose='message'`, `/api/messaging/files/{id}` as an attachment). `tenant.messaging.enabled=false` stops writing
  (503), reading goes on. Retention is `messaging_days` in `retention.purge`; every person column is in `INVENTORY`.
  The demo seeds its conversations and two teachers' office hours from `content/messaging.json`
  (`messaging.service.seed_demo`, `qa.office_hours.seed_demo`, from `store.seed_messaging` after the classwork):
  a messaging or office-hours test that expects none calls `msgfix.without_demo()` or deletes `office_hours` first.
  Scale: `tools/queryplan.py` builds 200 000 messages (scenario `messaging`), `tools/loadtest.py --scenario chat`
  (`docs/perf/messaging.md`). A teacher's Radar badge reads the `radar.summary` job's per-course list
  (`radar_course_high`), never the analysis in a request: every page polls the badges every 30 s.
  Review fixes (2026-12-22): `first_text` holds every earlier text apart by `domain.SEP` (read with `domain.earlier`,
  at most `MAX_EDITS`); «removed» is `blanked_at` (`0524`), never an empty text (a message of files only has one); an
  erasure marks a reported or held message deleted at once (`repo.retire`) and the purge blanks it later; a full poll
  answers the last message it gave as `last_id`; sending is reading (the author's unread count and own notices go);
  office-hours `cancel` reads the booking under the write lock.

- **Student planner (Task 54, `modules/planner`, `0540`–`0542`; `docs/plans/student/`).** «Mənim həftəm» makes no academic
  record: it reads the other modules through their services (`_sources`: a fixed number of queries) and writes only its
  four `planner_*` tables. A suggestion is computed on every read, never stored; an accepted one is a `planner_blocks` row.
  No answer holds a score, feedback or Radar's risk score. The rules are in `domain.py` and the page prints them: change
  both together. Attendance and score warnings are the job `planner.warnings`' rows (`warnings.py`): it follows the grade
  ledger by the setting `planner_seq`, computes a course before it takes the write lock and moves the pointer in that
  course's own transaction; `work` is read live. A level is told once, 30 minutes after it was reached (`notify_at`,
  `notified_level`), without a number. The page, the badge and the notice decide nothing: admission is the journal's.
  `tenant.planner.notices=false` stops the notices and the digest, `model` (off) lets the assistant ask the university's
  own model, never an external one; a question is kept nowhere. A write that merges into a stored row reads it after
  `repo.lock` (`put_prefs`). Retention is `planner.service.purge` in `retention.purge`. The demo seeds two blocks for
  `aysel` and every warning, told to nobody (`seed_demo`, from `store.seed_planner` after the integrity flows);
  `radar_seed._limits` keeps the attendance stories of `s030` and `s109`: a planner test that expects no block deletes
  `planner_blocks` first. Review fixes (2026-12-22): a past block still counts as an hour done, so `_sources` reads
  every block up to the horizon; a block is `done` (handed in, ticked) or `closed` (nothing more to do there), and the
  day's card and the assistant pass over both; an exam's `at` is its opening, then its closing while the window is open
  (`exam_ahead`); `overdue` is a missing work or a revision past its own time. `timetable.my_lessons` reads whole weeks,
  or a moved lesson leaves a class at its old time. The job skips a closed term's course, and `tell` holds a course's
  notices while the ledger has an event of it the job has not read. Names from the catalogue (a course, a room, a
  component) are plain parameters, a typed title is `Lit`, a support plan's title is an all-languages dict. Scale: `tools/queryplan.py` scenario `planner` (`docs/perf/planner.md`).
- **AI tutor (Task 51, `docs/plans/tutor/`, `docs/runbooks/ai.md`).** `modules/ai` owns the provider, limits, usage,
  events and insights; `ai_events` is read and written only in `ai/repo.py` (students only, never a question's text).
  The ask flow's order (`r_learning.tutor_ask`) is the security amendments': course (another's is 404 byte for byte, like a
  missing one: `_tutor_course`), consent, rate, locks, the exam/test block (423 *returned*, its event once an hour),
  the limits (reserved before answering in `ai.repo.own()`'s own transaction: «Yeni söhbət» never resets them), mode,
  masking, open assignment (hints only, no model), search, engine, output check, then every write in one short
  transaction: nothing is written while a model answers. A model is asked only when the operator, the administrator,
  the budget, the consent and the question all allow it; the offline engine is the default and every fallback. A
  Socratic follow-up («cavabı ver», «bilmirəm») with no section of its own is searched as the last real question before
  it (earlier follow-ups and check answers skipped; one without a source stays so: `tutor.follow_up`). A graded test's
  question is never a practice or check question (`graded_questions`), and a check question is of the answer's own
  topic or a gap cut out of the material. A consent withdrawal anonymises the counts before today only (today's counter
  holds the limits until `ai.usage_roll`); the ask's last consent check takes the write lock (`_ai_consent_to_write`).
  Earlier turns go to a model as data blocks inside the one user message, and a source is flagged on what is sent
  (material, heading, text). The material upload is `slow=True` (a PDF's extraction). The
  question set `tests/eval/tutor_az.jsonl` and `tools/eval_tutor.py` run in CI: a retrieval or ladder change re-runs
  it; a miss fixes the term list or the ranking, never a threshold. `ai.digest` tells a course's head weekly (counts
  only). The named rate limiters and `ai.repo.own()` keep their connections (per process and database file).

- **Teaching documents (Task 53, `modules/content`, migrations `0530`–`0532`; `docs/plans/content/`).** A block's
  `origin`, `cite`, `checked` and `edited` are the server's: `domain.merge` takes them from the stored copy, never from a
  client. A machine's block (`MARKED`) stops the submission until the teacher edits or confirms it; a `gap` until they
  write it. Sources are the course's own uploaded materials: never the FAQ, a replaced version or a material published
  from a document (`materials.doc_id`; the syllabus assistant leaves those out too). A citation is the material's text
  word for word (`tools/eval_content.py`); a miss fixes the rule, never the threshold. A document's reach is
  `service.reach`, read again under the write lock; a department head sees submitted versions only. Steps name their
  version in the path and check in the order 404, 403, 400, 409, 429. A published version is the course's one material of
  the document (`flow`): `INSERT INTO materials` has two writers (a test counts them), and any material published in one
  course moves the search's term weights in all of them: re-run `tools/eval_tutor.py` after a change of the demo's texts.
  Versions and steps are guarded by triggers (`contentfix.move` walks the chain in tests). A version is written of the
  text its page saw (`rev`), the title page over the one its form was opened with (`meta_rev`), a submission as an
  automatic version (it never meets the 50 kept by hand); a department head, the queue, the lists and every notice show
  the title of the newest version past `saved` (`seen_meta`), never the working one; live is `repo.LIVE` (a retracted
  newer edition leaves nothing live). «Yeni sillabusa uyğunlaşdır» (`adopt`) and a copy to other weeks rewrite the
  outcomes and the week keys. A refused autosave marks its place and moves nobody (`markInvalid` in the editor). The model is asked only by
  «AI ilə yaz», one section a call, outside the write lock (`assist_until` claims the document). `content_docs.authors` is
  a JSON list: triggers copy it to `content_authors` (0532) for the person's export. The demo's documents are FİZ-1103's
  (teacher `sebine`, seeded after the ledger's genesis by `store.seed_content`; `kafedra` holds a grant on that course):
  a test counting syllabi, the review queue or materials counts those too; ELM-2105 has no syllabus on purpose.

- **Joint acceptance (2026-12-22, `docs/review/joint-acceptance-2026-12-22.md`).** All programs walked together, 72 findings
  fixed; what to keep:
  - *Issued documents never change.* A payload carries its version `v`; `r_services._stored` gives an old version the old
    defaults, so it prints byte for byte as issued. New documents invent nothing: `docs.missing` refuses at preview and issue
    and names what the registry lacks. The holder's faculty, specialty
    and form of study (`study_groups.study_form`, 0155) come from the group, the running term the student studies in from the terms
    registry (`store.holder`), never from the profile's display text.
  - *An edit form reads the stored words.* A read that fills a form sets `req.raw_i18n = True`; otherwise saving in en or ru
    writes the translation over the university's Azerbaijani text.
  - *Prod shows no demo.* `test_acceptance_prod.py` opens every role's menu on an empty prod university and fails on a console
    error or on «demo», «sintetik», «pilot». Sample articles are drafts in prod until the university publishes them.
  - *The exam lock covers every channel*: messages, tutor, planner, the forum and the clubs.
  - *A score is told once*: the journal's publication sends one notice; a graded work not returned
    yet stays a draft cell. An erasure also removes the person's name from others' notices.
  - *An import's empty or absent optional column is «not stated»*: it erases nothing and is no conflict.
- **Guides and DPIA (2026-12-23).** «Bələdçi mərkəzi» is `content/guide.json`: articles per role for all eight roles; `test_content.py`
  fails on an unknown role, a link that is no route or a role with under 10 articles. A renamed button or a changed flow changes
  its article too: every «label» in a step is the screen's own. `docs/privacy/dpia.md` cites code and tests by name: a change of who
  reads what changes it. A request's words (form, letters, notes, file names) are for its student and its steps' offices:
  `r_services._outline` withholds them from the administrator and the leadership (a new field of `get_request` too), and no notice carries them. A dean's office's Radar
  is its faculty's students (`r_radar.served`, `Analysis.only`); its trend stays the university's counts.
- **Small notes (2026-12-23, `tests/integration/test_registry_and_logs.py`).** The audit page reads a row in words
  (`frontend/js/audit-actions.js`: `ACTIONS`, `ENTITIES`, `detailWords`); the stored row and the CSV keep the codes. An act whose
  detail holds a typed title, reason, note or file name is in `TYPED`, or the text would be reworded: `test_audit_actions.py` fails
  on a missing action, object or `TYPED` entry. A person or course filter goes through `directory.service.find_person` /
  `find_courses`; a scoped caller passes `among`, so a name outside its reach answers as one that does not exist, and a course code
  opens every offering it reads, each with its own students (`integrity.routes._reach`). A specialty's new faculty moves its groups
  (`groups_follow`, screen and import). `specialties.years_extramural` (0157) is the extramural length; a payload without that key
  prints as issued before. `store.holder(c, uid, at)` reads the year and term of the document's own day. Card titles are h2;
  `tests/e2e/a11y.js` also runs axe's `heading-order`.
  Second round: an aware timestamp (an exam's window) is shown on the university's clock (`core.js` `wall`, `app.tz` of the bootstrap),
  a naive one as stored. `/office/exams` also lists the students an open exam does not admit (`/api/exam-exclusions`) with the exception
  dialog. A document's revocation tells its holder once, without the reason; a support notice holds no word of the ticket; a staff read of
  the request queue is an audit row (`request_list`). «Qiymətlərim» draws one table per grading scheme. `GET /api/guide/sign-in` is public.

## Branch state (2026-11-25; the newest state is `docs/handover.md`)

The working branch `claude/tender-meitner-avsvvh` contains `main` plus all five open PRs (#1 audit, #2 docs, #3 security,
#4 Zəka Radar, #5 tests and CI), merged in the order #3, #5, #4, #2, #1 with their conflicts resolved, plus the spec, plan
and research, then Faza 1 (Tasks 1–9, Checkpoint A), Faza 2 (Tasks 10–17, Checkpoint B: `docs/review/checkpoint-b-2026-11-18.md`) and Faza 3 (Tasks 18–22 and 45, Checkpoint C: `docs/review/checkpoint-c-2026-11-19.md`) and Faza 4 (Tasks 23 and 25–30, with Task 36's job runner and e-mail outbox; Checkpoint D: `docs/review/checkpoint-d-2026-11-19.md`; Task 24 came later, see below) and Faza 5 (Tasks 31–35, 37 and 46; Checkpoint E: `docs/review/checkpoint-e-2026-11-19.md`) and Faza 6 so far (Tasks
38–43, the owner's decisions of 2026-11-21, Task 47's Forma №3 reader, Task 48's timetable builder and the language
change; Checkpoint F: `docs/review/checkpoint-f-2026-11-22.md`, every confirmed finding fixed), then Task 24 (the framework
map and the NICE import, from NIST's own file), Task 48's hours report and timetable export and Checkpoint F's open
checks (addendum: `docs/review/checkpoint-f-addendum-2026-11-23.md`; 28 confirmed findings fixed, OK-1 then left open).
Then the syllabus audit gaps without an owner decision, the timetable health check and repair, `timetable-replay`, the
Forma №3 department choice, the room boxes and the accessibility pass, reviewed in
`docs/review/checkpoint-f-addendum-2026-11-24.md` (25 confirmed findings fixed; OK-1 closed; SEC-8D5-1 decided by the
owner on 2026-11-24: option (a)). Since 2026-11-24 the owner keeps `main` on GitHub equal to the working branch after each
green full run (Render deploys `main`); the five PRs are superseded. On top of `42f8bcb`, `integrate-wf-27f`
(pushed 2026-11-25) adds the Windows CI job, the screens measured at university scale, the built-in framework texts checked against their
sources and the single server's alerts and hourly backups, reviewed in `docs/review/checkpoint-f-addendum-2026-11-25.md`
(16 confirmed findings fixed). Task 44 (release) waits for the owner's inputs (`docs/runbooks/release-v1.md`): Checkpoint F's
gate is not passed.

## Product direction

AzTU is **replacing all of its existing systems** with this product (not an overlay). Read these before adding features:

- `SPEC.md` — objective, replacement matrix, capability map (stable module ids), target layout, code style, boundaries, success criteria.
- `tasks/plan.md` and `tasks/todo.md` — 6 phases, 48 tasks with acceptance criteria and verification commands, migration waves,
  record owner per entity. `docs/review/plan-review-2026-11-16.md` — the 24 review findings and the fixes applied.
- `docs/CODEMAP.md` — what the current code really does, with file:line evidence and a capability inventory.
- `docs/research/` — market, law, SEB and NIST research, verbatim; `docs/report/zeka-vahid-hesabat.html` — the unified report.

Facts that shape the plan:

- The academic core has no write path today: attendance, grades, timetable, users, courses and enrolments are only created by
  `seed()`. A teacher cannot mark attendance or enter a grade.
- Throughput: one process gives about 270 req/s on the read scenario at 300 clients with 0 errors, on the demo, faculty and
  university datasets alike; 4 processes about 830 (Tasks 6–7, `docs/perf/baseline.md`). Before the gate it fell to 47 at 20
  clients.
- New code goes into `backend/zeka/modules/<id>/{domain,service,repo,routes}.py`; `domain.py` has no I/O, SQL lives
  only in `repo.py`, routes register on the legacy router (`legacy/routes.py` imports them). `identity` is the first. The existing frontend is kept and extended.
- Third-party plugins (ponytail, agent-skills, ecc, claude-mem) may be missing at the start of a cloud session; they load after a resume.

## Working rules set by the owner

- Reply in Azerbaijani, in short sentences. End every reply with what was not verified and the remaining risk.
- Commit and push to the session's own working branch at every checkpoint without asking (standing permission from the
  owner, 2026-11-16, for the V1 sprint). `main`, other branches, tags, merging PRs and force-pushes still need asking first.
- Work in the order spec → plan → build → test → review → ship. For code review, try to refute each finding with a
  separate agent and fix only what is confirmed.
