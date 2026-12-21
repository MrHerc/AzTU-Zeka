# Grade ledger: measurements (Task 49)

## The ledger's start (I-03)

`journal.ensure_baseline` runs once in a database's life, at `store.init` (the supervisor with `--workers`): a
`genesis` event (each ledger table's row count and the SHA-256 of its rows, each row SQLite's `quote()` of its columns
joined by `|`), then one `baseline` event per score cell, final grade, lesson's marks and opening balance.

Measured 2026-12-17 on the shared build machine (two other test suites running), Python 3.13, a temporary data
directory, synthetic rows at university scale on top of the demo seed:

| rows | events | time |
|---|---|---|
| 421 440 score cells, 60 000 final grades, 2 697 300 marks on 89 910 lessons | 572 992 | 37.6 s |

Target: under 60 s. The script: one `store.init(reset=True)`, the ledger emptied, the rows bulk-inserted, then
`ensure_baseline` timed alone (`/tmp`, not kept in the repository). A first pass took 60.8 s: the per-row JSON of the
state hash was replaced by SQLite's own `quote()` text, which halved the hashing.

## The nightly check (I-24) at university scale

Measured 2026-12-20 on the shared 4-core build machine (two other test suites running, load average 3–7), Python 3.13,
a scratch data directory: the demo seed, then 10 000 students in 334 groups, 2 000 courses of the demo term (59 884
enrolments), 90 000 held lessons with 2 694 780 marks and 359 304 published score cells, bulk-inserted before the
ledger's genesis; each step of the nightly job timed alone.

| Step | Rows | Time |
|---|---|---|
| `ensure_baseline` (the ledger's start, once in a database's life) | 452 626 events | 20.6 s |
| `refresh_open_finals` (the job's first step: open finals follow the lessons held) | 59 919 final grades, each an event | 16.9 s |
| `check.run`, the seven checks (backup skipped: no backup set) | 512 545 events | 18.9 s, again 20.1 s; clean |

Target: under 5 minutes. The check reads in one read transaction on its own connection: in WAL mode it takes no lock
that a request waits on, and the job waits while an exam is open. The script (not kept in the repository) seeded the
rows with `INSERT` and timed each function; the same scale is what `tools/queryplan.py --dataset university` explains.

## The read path: a request's connection is kept (I-31)

The grade ledger's guards added 49 triggers (15.8 KB of SQL) to the schema. SQLite reads the whole schema on a
connection's first statement, and every request opened a new connection: a connection and its first query went from
0.89 ms to 1.36 ms, about a fifth of a short read. Since this batch a request takes a kept connection of the same
database file and gives it back (`store.take`/`store.give`, at most 8 kept per process; a file made anew is never read
through an old connection; a forked worker starts with none). Measured in process, one client, the faculty dataset
(median of two runs, ms per request):

| Route | Base `810d54e` | Before keeping connections | Now |
|---|---|---|---|
| `GET /api/student/home` | 4.0–4.3 | 4.7–5.2 | 2.6–2.7 |
| `GET /api/schedule` | 2.5–3.1 | 3.2–3.3 | 1.4–1.5 |
| `GET /api/courses` | 3.2–3.8 | 4.1–4.3 | 1.9–2.0 |

## The 300-client read scenario

`python tools/loadtest.py --scenario read --users 300 --seconds 30`, one process unless named, base and this branch run
back to back on the same machine (its load in the second column):

| Dataset | Load | Base `810d54e` | This branch |
|---|---|---|---|
| faculty | 2.4–3.9 | 166–173 req/s, 0–1 × 5xx | 210–235 req/s, 0–1 × 5xx |
| faculty, `--fail-on-errors` | 2.1–3.2 | — | **227 req/s, 0 errors**, p95 3.7 s |
| university | 2.5–5.2 | 102 req/s, 498 × 503 | 147 req/s, 290 × 503 |
| university, `--workers 4` | 9.3 | — | **882 req/s, 0 errors**, p95 0.95 s |

The 503 answers are the handler gate's queue wait (`ZEKA_QUEUE_WAIT`) on a machine shared with two other test suites;
the base commit has more of them on the same data. One process on the university dataset does not reach the 0 errors of
`docs/perf/baseline.md` (measured on an idle machine); four processes, as the deployment runs them, do.

## Query plans

`python tools/queryplan.py --dataset university`: no full scan of a table with more than 1 000 rows on any route but the
leader's (reported, as before). Task 49 adds to it the grade ledger's filters, the alerts, the audit filters and the
term's statements list as the dean's office, the academic office, a teacher and a department head read it (1 071
statements). The department head's list scanned every course: its scope is now one indexed lookup per grant
(`journal/repo.HEADS`, `0499_course_department_index.sql`). p50 of the ledger, alerts and audit pages: 3–7 ms (the
audit CSV 25 ms); the statements list: 96–103 ms (it counts the term's enrolments by group on each page).
