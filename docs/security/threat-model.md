# Zəka: threat model for identity, exams and the academic record (STRIDE)

Scope: the three areas where a breach changes a student's record or a degree. Identity covers sign-in, sessions, roles,
the second factor and API keys. Exams covers the exam session, answers, grading, release and the exam log. The academic
record (Task 49, 2026-12) covers scores, attendance, final grades, statements, corrections and the grading rules. Every
mitigation names its code and its test; an accepted risk says why it is accepted and what would change the decision.
The controls are in `docs/security/nist-csf-profile.md`.

Actors:
- **Student**: may try to cheat or to read others' records.
- **Staff member**: a teacher, a dean's office, the academic office or a department head. Acts within a scope, and may
  overreach.
- **Administrator**.
- **Outsider on the network**.
- **Someone holding a database copy**: a backup thief, or an insider with file access.

## Identity

| STRIDE | Threat | Mitigation (code · test) | Residual |
|---|---|---|---|
| S | Password guessing, credential stuffing | scrypt hashes, NIST 800-63B policy, throttling per account and per client (IPv6 /64), account lock after 100 failures (`modules/identity/` · `test_auth_login.py`, `tests/unit/test_passwords.py`) | Low |
| S | A stolen staff password | TOTP required for every staff role; a code works once in its window; 5 wrong codes cancel the sign-in (`test_mfa.py`) | Low |
| S | Demo login on a reachable host | Prod mode has no demo routes; demo on a non-loopback host needs `ZEKA_ALLOW_OPEN_DEMO=1` (`test_auth_login.py::test_prod_signs_in_with_a_password_and_has_no_demo_login`, `test_modes.py`) | Low |
| T | A session id fixed or replayed | The id is renewed at sign-in and at every privilege change (`rotate_session`); only its SHA-256 is stored (`test_sessions.py`) | Low |
| T | A forged cross-site request with the user's cookie | Origin and content-type checks (`test_security_review.py::test_cross_site_requests_with_cookies_are_refused`) | Low |
| R | A staff member denies an act | Audit rows for role switches, grants, grade changes, exports, e-service steps (`request_events.role`); the audit table is append-only by trigger and keeps a row at least a year (`0410`, `test_security_review.py::test_the_audit_log_is_append_only_and_keeps_a_row_at_least_a_year`) | Low (someone holding the database file can drop the triggers) |
| I | A database copy reveals live sessions | Sessions are hashed (`test_sessions.py::test_a_copy_of_the_database_holds_no_usable_session`); backups encrypted | Low: TOTP seeds are encrypted (R1) |
| E | A user acts in a role they do not hold, or outside its scope | The session's role is checked against `role_grants` on every request; scopes per role (`tests/security/test_roles.py`, `test_staff_scope.py`); every route pinned (`test_authz_matrix.py`) | Low |
| E | A student holding a staff grant decides their own request | Refused (Checkpoint E, SR46-1 · `test_service_honesty.py::test_a_student_with_a_staff_grant_decides_no_request_of_their_own`) | Low |
| E | An API key reaches a cookie route, or a cookie reaches a key route | Key routes read only the Bearer header and return before the cookie path (`test_api_tokens.py`) | Low |

## Exams

| STRIDE | Threat | Mitigation (code · test) | Residual |
|---|---|---|---|
| S | Someone else sits the exam for the student | The exam session ends every other session of the student; a sign-in during the attempt is logged and does not reach the exam (`test_exam_page.py`, `tests/security/test_exam_scope.py`) | Medium: identity at the desk is the proctor's job |
| S | The exam opened outside the hall or the browser | The exam's network list on every request; Safe Exam Browser config key and browser exam key checks (`test_proctor.py`, `test_seb_verify.py`, `tests/unit/test_seb_config_key.py`) | Medium: SEB 3.x on Windows still needs the owner's manual test (R4) |
| T | Answers changed after submission, or a score changed after grading | Each attempt is frozen at submission (answers' SHA-256, form seed); grading and release write events; `manage.py exam-verify` finds a changed answer or score (`test_exam_verify.py`) | Low |
| T | The exam log rewritten | A hash chain, append-only by trigger (`0301`), the root mailed at closing to the teacher and the dean's offices; `exam-verify --root` catches a chain rewritten in the database (`test_exam_verify.py`, `test_exam_chain_concurrency.py`) | Low, while the mailed root is kept outside the server |
| T | An answer after the deadline | Refused by the server's clock; autosubmit at the deadline (`test_exam_core.py`) | Low |
| T | A migration import writes during an exam | A writing import refuses while an exam is open; `--force` is audited (Task 38 · `tests/migration/test_etl.py::test_no_writing_import_while_an_exam_is_going_on`) | Low |
| R | A student denies having submitted, or a proctor denies an action | Every exam event in the chain with its time; proctor actions need a reason and are audited (`test_proctor.py`) | Low. AU-10 (non-repudiation by signature) is **not claimed** |
| I | Questions or keys reach a student before or outside their attempt | Exam questions out of the tutor's index, of practice and of Radar; a student sees only the public keys of their own form (`tests/security/test_exam_item_leak.py`) | Low |
| I | Results seen before release | Results visible only after release, to the course's teachers before it (`test_exam_release.py`) | Low |
| D | The server overloaded at the exam's start | The handler gate and the queue wait (503 with Retry-After); the load test of 300 students (`docs/perf/baseline.md`; Task 42 for 500) | Medium until Task 42 measures 500 on the university dataset |
| E | A teacher or department head of another course manages the exam | `may_manage` by the course's teachers and the department head's grant (Checkpoint D, SR-1 · `test_checkpoint_d.py`) | Low |

## The academic record (Task 49)

The weaknesses the audit of 2026-12-06 confirmed (V1–V9, S1) and the gaps found in the code (N1–N10) each have an attack
test in `tests/security/test_grade_integrity.py`: the attack answers 4xx, changes nothing and leaves an audit row under
its request id; `tests/integration/test_integrity_e2e.py` runs the whole cycle and ends with a clean integrity check.

| STRIDE | Threat | Mitigation (code · test) | Residual |
|---|---|---|---|
| T | A score, mark or final changed in the database behind the application | The grade ledger: every write is an HMAC-chained event with a key outside the database (`core/ledger.py`, `0490`); append-only triggers; the daily root mailed and appended outside; the nightly check replays the ledger against the tables (`modules/integrity/check.py` · `test_integrity_check.py`) | Low, while the key, the database and the outside folder are held by different people |
| T | A closed statement's score rewritten (V2, V3, V4) | Lock rows and triggers on every cell of a closed statement; a correction needs the dean's office and the academic office (two other people) and a registered order with its scan (`journal/corrections.py`, `0491` · `test_statements.py`, `test_grade_integrity.py::test_v4_…`) | Low |
| T | An online exam's score edited by hand in the journal (V1) | The journal refuses the cell; the teacher regrades on the exam's page, written in both chains; the nightly check compares them (`test_grade_integrity.py::test_v1_n4_…`) | Low |
| T | A partial or retroactive grading rule (V5, N1) | A whole value only, as a proposal the academic office approves; each term and course keeps a snapshot; a course with a closed statement is never recomputed (`journal/schemes.py` · `test_grade_integrity.py::test_v5_…`, `test_n1_…`) | Low |
| T | Scores imported over published ones (V7) | No score or opening import from the screen; the command line names who imports, skips locked cells and overwrites a published score only with a reason, each an alert (`test_statements.py`, `test_grade_integrity.py::test_v7_…`) | Low |
| T | Everyone unnamed marked present (V8) | Only the students named change; "all present" is an explicit count checked by the server (`test_grade_integrity.py::test_v8_…`) | Low |
| E | The administrator writes the record (V6, N3) | The administrator is a technical role: it reads, never writes a score, mark, opening, exception or close, and never holds an academic role (`0496` · `test_grade_integrity.py`, `WRITES`) | Low |
| E | A grant without a scope covers the university (V9) | A department head's or dean's office's grant names its scope; an old one covers nothing (`0496` · `test_grade_integrity.py`) | Low |
| I | A seminar teacher reads other groups' work and scores (S1) | `journal.service.scope_students` limits the table, ledger, statements and submissions (`test_grade_integrity.py::test_a_seminar_teacher_…`) | Low |
| I | An id outside one's scope reveals that it exists (SA-18) | The same 404 body as an id that does not exist, for another faculty's office, another course's teacher, another group's seminar teacher, a student and the administrator (`test_grade_integrity.py::test_sa18_…`) | Low |
| S | One administrator gives a staff account a way in, links an identity or changes SSO (N2, N7, N10) | A second administrator approves with the second factor; the owner is told; a link by e-mail, never a password shown when e-mail works; no way into a student's account during an exam (`identity/requests.py` · `test_admin_requests.py`, `test_grade_integrity.py::test_n2_…`) | Medium: two administrators acting together |
| R | Who changed a score, from where, under which request | Ledger events carry the actor, role, session and request id; the audit carries the address; refused writes are audit rows too; the audit is exported outside (`core/reqctx.py`, `integrity/export.py` · `test_request_context.py`, `test_integrity_export.py`) | Low |
| E | A stolen staff session changes scores | Step-up: publishing, changing, submitting, closing, correcting, schemes, the term, grants and settings ask the second factor within 5 minutes; four acts that cannot be undone ask the code in their own body; a session that moved network asks again (`test_stepup_limits.py`) | Medium: within the 5-minute window an XSS acts as the user (accepted, SA-24) |
| D | A flood of writes or resets | Write limits per account across sessions and workers; reset requests limited per account and address (`test_stepup_limits.py`, `test_password_reset.py`) | Low |
| I | Scores or reasons sent to an external AI | Off in prod until `ZEKA_EXTERNAL_LLM=1`; no consent counts while it is off; prompts hold course material only (`test_privacy.py::test_in_prod_the_external_ai_stays_off_…`) | Low |

## Accepted risks and the risk register

**R1, TOTP seeds (Task 12; closed by `0550`).** The seeds are encrypted with AES-128-GCM under a key derived from the
integrity key, which is kept outside the database, the data directory and the backups (`core/ledger.py`, `seal`). A copy of
the database or of a backup gives no code; a seed copied to another account or written in clear is not read. Left: whoever
holds the key file and the database reads the seeds. The copy a migration saves before `0550` still holds the clear ones:
delete it after the upgrade (`docs/runbooks/integrity.md`). The clear seeds are encrypted once, with the registry's one
signing (R2); someone who can write to the database can still replace a password hash or remove the factor.

**R2, documents signed with a key (Task 45; closed by `0550`).** An issued document's whole row (its text, hash, holder,
code, status, revocation and replacement) and a published syllabus's digest, code and publish step carry an HMAC under the
same key. A row changed together with its hash, or a revocation taken back, shows "changed" on the public page and is a
finding of the nightly `documents` check. Left: someone with write access can put back an earlier signed state of the same
row from a copy (a document as it was before its revocation), and can remove every seal and the `registry_sealed` mark, which
makes the next start sign the rows as they are; that start writes an audit row, which the audit export takes outside. A
published syllabus is signed by its course's id: its public page shows the course's code, name and term from the directory
as they are now, and whether a later version replaced it from the versions there are, so changing or deleting those rows in
the database changes that page. The seal is for this registry, not a signature a third party can check without it (that is ASAN İmza).

| Id | Risk | Decision | Owner | Revisit when |
|---|---|---|---|---|
| R1 | TOTP seeds in clear in the database | Fixed (`0550_seals.sql` · `tests/security/test_registry_seal.py`) | Development | The key and the database have one custodian (R5) |
| R2 | Document hash without a key | Fixed (`0550_seals.sql` · `tests/security/test_registry_seal.py`); an earlier signed state of a row can be put back | Development | Third parties need a signature they can check themselves |
| R3 | No append-only protection on the audit table | Fixed (`0410_audit_append_only.sql`, Task 41) | Development | — |
| R4 | SEB 3.x not tested by hand | Open | Owner | Before the first SEB exam |
| R5 | One person holds the ledger's key, the database and the outside folder | Accepted with controls: the daily root also goes by e-mail to the academic office and the security contact; deployment puts the key and the folder on another custodian (`docs/runbooks/integrity.md`) | Owner and AzTU IT | The custody is decided at deployment |
| R6 | Two administrators, or a dean's office, the academic office and the order's enterer, act together | Accepted: the flow does not stop collusion; each act is an alert to leadership and the security contact and stays in the ledger and the outside roots | Owner | An incident or the pentest shows it is used |
| R7 | An XSS acts within the 5-minute step-up window | Accepted: the four acts that cannot be undone ask the code in their own body; the CSP forbids inline scripts | Development | The pentest finds an XSS |
