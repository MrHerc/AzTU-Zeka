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
