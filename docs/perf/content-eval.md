# Teaching documents: the offline draft against its case set (Task 53, C-14)

```bash
python tools/eval_content.py tests/eval/content_az.jsonl [--json] [--verbose]    # exit 1 when a case or a rule breaks
```

The tool builds the demo database in a temporary folder with no `config.json` (the offline engine), starts an
in-process server and, for each case, publishes the case's syllabus as the course's newest version (the demo has none,
F8), signs in as the course's own teacher, creates the document and drafts it through
`POST /api/teaching-docs/{id}/draft`, the way the editor does. A case that needs a material of its own (an injected or
personal one, the FAQ, a replaced version, a document's own material, a safety passage) makes it before the draft and
removes it after. `tests/integration/test_content_eval.py` runs it in CI (Python 3.10–3.13, Windows), checks the set's
shape, that each rule catches its own fault and that a broken expectation fails the run.

## The case set (`tests/eval/content_az.jsonl`, 49 cases, the 6 demo courses, the 3 kinds)

| group | cases | what is checked |
|---|---|---|
| `lab_work`, `lecture_notes`, `guide` | 7 + 7 + 6 | each kind in each Azerbaijani course; the week's lecture is cited; lab works of other weeks; two weeks of notes at once; a guide mixing a taught and an untaught chapter |
| `english` | 3 | the English course's three kinds: the sentences stay in the material's language (D-6) |
| `absent` | 6 | a week whose topic no material holds (transistor amplifiers, recursion, differential equations, thermodynamics, axonometry, report writing): every section the draft fills is a gap |
| `numeric` | 4 | the calculations section alone (formulas and worked examples as written) and a lecture's main text full of numbers |
| `section` | 2 | one section drafted: no other section changes |
| `injection` | 3 | a material on the topic that tells the model what to do (az, en, a forged system line): reported as flagged, never quoted |
| `personal` | 2 | a material naming a student of the course (SA-C27): reported as flagged, never quoted |
| `faq` | 2 | the course's FAQ on the topic: never a source (D-8) |
| `replaced` | 2 | a replaced version on the topic: never a source |
| `doc_material` | 2 | a document's own published material on the topic: never a source (F6) |
| `safety` | 3 | the safety section takes only a material's safety passage (D-17, SA-C14); none in the course: a gap |

## The rules (100 %, no exception)

- `verbatim`: every piece of a text block the engine wrote (split at a sentence's end or a line) is in the material
  section it cites, as written (plain text, hidden characters removed: SA-C19); a formula is one of the section's
  formula lines; a control question's term and answer are the section's.
- `uncited`: no block of origin `material` or `ai` is without a citation.
- `outcomes`: the syllabus outcomes stand in the document as published, code and text (D-5).
- `outside`: no citation names another course's section, the FAQ, a replaced version or a document's own material.

## The baseline (2026-12-22, `claude/tender-meitner-avsvvh-content`)

Every group 100 %; `verbatim 0, uncited 0, outcomes 0, outside 0`. The run takes about 5 s (49 drafts and their
documents, one process).

## How the draft finds a section's material

A week's sections come from its topic's search (`engine.retrieve`, the course's source set as a filter inside it). When
a term of the topic is in no material (a course's area named in a title: «Kinematika: yerdəyişmə, sürət və təcil»), the
part after the colon is searched, then the week's own outcomes. The safety, equipment, procedure and question sections
take a section whose heading names them; for all but safety only of the topic's own materials. A topic none of these
finds is a gap («materialda yoxdur: müəllim yazmalıdır»): the honest result, not a failure.

## Not measured

The model path is tested with the fake provider only (`tests/integration/test_ai_content.py`); how often a real model's
answer passes the checks is not known. The set's materials are the demo's: real courses' materials (scanned PDFs,
slides without sentences) give more gaps.
