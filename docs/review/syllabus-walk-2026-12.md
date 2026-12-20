# Syllabus program: browser walk (2026-12-19)

## Scope

Batch 5 (S17) of `docs/plans/syllabus/final-plan.md`, §3 "Brauzer gəzintisi", on branch
`claude/tender-meitner-avsvvh-syllabus` from `4403feb` (batch 4). The walk is a script, so it can be run again:

```bash
ZEKA_DATA=/tmp/walk ZEKA_JOBS=0 python backend/run.py --port 5091 --reset
ZEKA_DATA=/tmp/walk node tests/e2e/syllabus_walk.js http://127.0.0.1:5091 az|en|ru <screenshot dir>
```

`tests/e2e/syllabus_walk.js` changes the database it runs on (never point it at `data/`). For each language it
creates its own course (`WK-AZ`, `WK-EN`, `WK-RU`, head teacher `rauf`, the department head's department, the
current term) and walks the plan's nine steps through the UI where the plan names a screen. It uses the API only to
write the syllabus's text and to enter one score. Each screen is opened at 1440×900 and 390×844. The script records
JS errors, 5xx answers, every 4xx, a page wider than the screen and, in en and ru, each visible line still in
Azerbaijani that is not the walk's own data. That makes 37 screenshots per language. The last run was on a fresh
database, all three languages in a row (az, en, ru).

Roles: head teacher (`rauf`), department head (`kafedra`), dean's office (`nigar`), academic office (`tedris`), a
faculty-scoped academic office (`rauf` with an `academic_office` grant on the faculty, acting in that role), leadership
(`rektorluq`, the public check), student (`aysel`, enrolled through the directory API) and admin (setup). A unit
teacher was not walked separately: the course has no units.

## The nine steps (each language)

| # | Step | Seen in az, en and ru |
|---|---|---|
| 1 | Draft → checklist → fix a block → save | The empty state says there is no material. «Layihə hazırla» writes no outcome and focuses N1. «Versiya 1 saxlanıldı». 16 blocks (N1 untaught and unassessed, 14 placeholder weeks), «Təsdiqə göndər» disabled. After the text was written, one block was left: N2 not assessed. Its line focuses `outcomes.1.text`. Ticking N2 on the exam component and saving leaves no block, and the button is enabled. |
| 2 | Dean's office note → teacher resolves | The note is written on «Həftəlik plan» from the read screen. The toast says the teacher was told, and the teacher has «Sillabusa şərh yazılıb: …». The editor shows 1 open note, «Həll olundu» brings it to 0. |
| 3 | Submit → head returns → fix → submit | The confirmation, then «Təsdiqə göndərildi». The head's queue and decision window, then «Geri qaytar» with a note. The editor's banner reads «Versiya 3 geri qaytarılıb · date · note · Düzəldib …» (en and ru: translated, the note as written). A fixed version is submitted again. |
| 4 | v4 submitted, v5 draft → v4 approved with protocol | Statuses `5:draft, 4:approved, 3:returned`. Protocol № 12 of yesterday. The read screen shows «Protokol № 12, dd.mm.yyyy» under the approval step. |
| 5 | v5 submitted → v4 withdrawn → v5 approved | Statuses `5:submitted, 4:withdrawn`. Badge «Geri götürülüb» / «Withdrawn» / «Отозвано». Step «Geri götürüldü: yeni versiya göndərildi». |
| 6 | A score, publication with permission → student → print → QR → check | The window opens with the permission box (the course has a score). Ticked, with a reason, then «Sillabus dərc olundu». The student's course page has «Sillabus». The printed page has its QR and code. The public check reads «Sillabus qüvvədədir». In the demo the stamp is «DEMO» (C16). |
| 7 | A newer version published with a note → old code «replaced» → student told | The first code now reads «Sillabus əvəzlənib … qüvvədə olan versiya 6». The student's newest notice is «Fənnin sillabusu yeniləndi: …» («The course syllabus was updated», «Силлабус дисциплины обновлён»). |
| 8 | Batch drafts of the next term | «Layihələri hazırla» queues 7 courses. The walk's course offered again in 2027-Y is copied from its published v6 (C5): `source.kind = copy`, the editor says «Köçürülüb: WK-AZ … versiya 6», the teacher gets «Sillabus layihəsi hazırdır». The demo's next-term courses (ELM-2206 and others) have no material and no earlier syllabus, so no draft is made and their heads get «Sillabus üçün məzmun lazımdır». |
| 9 | Faculty-scoped academic office | Queue and overview show only the faculty's courses. A course of a second faculty (`WK-OTHER`) is in neither, and `GET /api/syllabi/{id}` answers 404. |

The plan's acceptance criteria were all met in the last run:

- No JS error and no 5xx in any language. No 4xx was seen: every refusal the walk meets is a disabled button, not a
  request.
- No screen is wider than 390 px. This includes the printed syllabus and the public check.
- The en and ru screens have no untranslated line. The lines flagged were data: course names written in another
  language's run, the product name «Zəka Radar», avatar initials «RƏ», the demo quiz «Məşq: Sinusoidal cərəyan».
- No «Həftə 16» in «Cədvəlim». The head teacher's view is checked by `tests/e2e/syllabus.js` (batch 4). The
  reviewer's view was checked here on ELM-2105 in three languages at both widths.

## Findings, fixed

| Id | Where | What was wrong | Fix | Commit |
|---|---|---|---|---|
| W-1 | decision window | The approve button and its confirmation said «Təsdiqlə», the key of every generic confirmation: en «Confirm», ru «Подтвердить». | The step has its own key «Sillabusu təsdiqlə» (Approve, Утвердить): one key, one sense. | `e04259c` |
| W-2 | editor, read screen, decision window | The outcome column of the weekly plan and the assessment table was «Nəticələr», the exam module's key: en «Results», ru «Результаты». | These columns use «Təlim nəticələri» (Learning outcomes). | `e04259c` |
| W-3 | overview, 390 px | The search field was squeezed next to the department list («Код»). | A minimum width of `min(100%, 14rem)`: on a phone it takes its own line. | `e04259c` |
| W-4 | public checks (document and syllabus), 390 px | The label touched its value: «Дата публикации20.12.2026». | `.v-card th` has right padding. | `e04259c` |
| W-5 | printed syllabus | `table-layout: fixed` with no widths split each table into equal columns, so the outcome text got a quarter of the page. With no course description, an empty «Fənnin təsviri» heading was printed. | Column widths per table (`outcomes`, `plan`, `assess`), with others for a phone where every header word fits. Header cells use `box-sizing: border-box`, otherwise the last column was squeezed by the padding. An empty description prints no heading, like the aim. | `464599f` |
| W-6 | «Cədvəlim» on the read screen | For a course with no syllabus, a reviewer saw all 15 weeks under «… no row in the weekly plan: add the weeks», and the count said «the weekly plan shows each week's dates». | With no plan there is no week to add, and the count names no plan. A reviewer is never told to add a week (own key). | `94a8344` |
| W-7 | batch drafts | Each click of «Layihələri hazırla» queued the courses without content again. Their heads got «Sillabus üçün məzmun lazımdır» again, also by e-mail. | The notice is sent again only once the earlier one was read (`repo.unread_notice`, `idx_notif_user`). | `defa3a8` |

W-1 to W-4 and W-7 were fixed before the last run of the walk, and that run confirms them. W-5 and W-6 were found while
reading that run's screenshots. They were checked afterwards on the same server:

- W-5: every header and data cell of the three printed tables was measured at 390 and 1440 px. No cell overflows. The
  column widths are 39/146/79/93 px for the outcomes at 390 px, and 59/320/111/163 px at 1440 px.
- W-6: «Cədvəlim» on ELM-2105 was opened as department head and teacher in three languages at both widths.

Each fix has a test:

- `test_syllabus_pages.py`: `…no_week_to_add` and the existing e2e checks for W-1.
- `test_syllabus_print.py`: `…no_empty_heading_and_the_text_columns_are_the_wide_ones`.
- `test_syllabus_drafts.py`: the extended `…told_once`.
- W-3 and W-4 are layout only. They were checked by the walk's width check and by screenshots.

## Checked and not a defect

- **A replacing publication told the student only with a note.** The first walk published v6 through the API with no
  note, and the student was not told. This follows `decisions.md` C6 (authoritative): a replacement tells the
  enrolled students only when a note is written. The walk now publishes v6 in the window with a note.
- **«hazırlanır: N» stays above zero after `manage.py jobs run`.** The job drafts 5 courses per run every 30 s. A
  second `jobs run` in the same 30 s is not due. With the job runner on (not `ZEKA_JOBS=0`), the rest is drafted on
  the next cycles. The walk calls the job directly four times.
- **A checklist line for an unassessed outcome focuses the outcome's text.** That is the `where` batch 4 chose: the
  outcome is the item, and the component tick boxes are on the same screen.

## The rest of S17

- i18n: `extract` gives 0 untranslated keys. `stats` is 100% (ui 3044, server 1464, content 1512). `lint` gives 65
  findings, down from 70 on `810d54e`, so there is nothing new. One Russian term for a review comment
  («комментарий», not «замечание» as well) and «lead teacher» everywhere (`178aa8e`).
- Query plans (`07cbd93`): the queue and the overview as a faculty's academic office, the overview as a department
  head, review notes as the department head, dean's office and faculty office, and «Cədvəlim» (`mine`) as teacher,
  academic office, dean's office, department head and faculty office. `tools/queryplan.py --dataset university` has no
  full scan outside the leader's known ones. The public check is in the `syllabus` scenario. Courses: 2 513, versions
  2 400, notes 2 400.
- Prod (SA-16, `f64268c`): `test_syllabus_prod.py`. The whole flow runs on password sessions with each staff member's
  second factor: draft, submit, note, approve with protocol, publish, the student's read, print, public check, overview.
  No answer contains «DEMO», and the print says «Elektron imza ilə təsdiqlənməyib». A cross-site submission, approval,
  publication or batch-draft request is 403 and changes nothing.

## Not verified, remaining risk

- The walk ran on the demo dataset (one faculty). The second faculty for step 9 was made by the walk.
- A unit teacher's view and a leadership read screen were not walked step by step. They are covered by
  `test_syllabus_scope.py` and the a11y screens.
- The printed syllabus was checked on screen at 390 and 1440 px, not printed on paper or saved as PDF from a browser's
  print dialog.
- Screenshots were read for the key screens (editor, read screen, queue and window, overview, print, check,
  notifications, the copied draft). Not every one of the 111 was read: the rest rely on the automatic checks.
