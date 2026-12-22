# Handover: Zəka, üç proqram və birləşmə

Yenilənib: 2026-12-22, 08:10 UTC. Sessiya kontekstini sıxanda, konteyner dəyişəndə və ya iş yarımçıq qalanda əvvəl bu faylı oxu.

> **Son vəziyyət (09:10 UTC).** Yekun qəbul PASS verdi: `docs/plans/acceptance-final.md`. 11 tapıntının hamısı düzəlib: SEC-MRG-A..D və F1..F7.
> - Birləşmə budağı iş budağına birləşib: `1147fe1`. `main` eyni commit-ə fast-forward olunub və push edilib. Render deploy olunur.
> - Merge-dən sonra keçənlər: ruff, mypy (160 fayl), node, i18n 100%, matris, layers, privacy, import və program_merge testləri (85 keçdi).
> - Düzəlişlərdən sonrakı tam dəst: 3418 keçdi. 5 xəta yalnız `test_import`-un TX guard-ındandır. Fayl tək işlədiləndə 21 test keçir.
> - Bağlandı (2026-12-21): `test_a_new_batch_revokes_the_old_codes` öz fakültəsində öz tələbəsini aktivləşdirir. Fayl tək testlə, düz və tərs sırada keçir. Tərs sıra üç Forma №3 testinin də sıraya bağlılığını göstərdi: o da düzəldi.
> - Render 09:07 UTC-də yeni versiyanı yayımlayır.
>   - `/healthz` 200 qaytarır.
>   - `frontend/js`-in 40 modulunun hamısı və `sw.js` 200 qaytarır.
>   - `index.html` `m-classes`, `m-work`, `m-integrity` və `m-push` stillərini yükləyir.
>   - Giriş koduna görə daxil olub ekranları gəzmədim, yalnız fayllar və `/healthz` yoxlandı.
> - Sahibə hesabat verildi. Ehtiyat yoxlama silindi. **Bu iş bitib.** Qalanlar sahibin qərarlarıdır (5-ci bölmənin sonu).
> - Aşağıdakı 4-cü və 5-ci bölmələr tarixçədir.
>
> **Windows serveri (2026-12-21, sahibin seçimi: Render deyil, öz kompüteri).** Sahib bu seçimləri etdi: demo rejimi, DNS Cloudflare-də.
> - Skript `infra/windows/zeka-server.ps1` və təlimat `docs/runbooks/windows-server.md` `main`-dədir (`a39faa8`).
> - Server yalnız `127.0.0.1`-də dinləyir (susmaya görə 5070, `-Port N`) və Cloudflare Tunnel arxasındadır. Öz giriş kodunu `data\access-code.txt`-də saxlayır.
> - Hər dəqiqə `main`-i izləyir. Yeni commit gələndə (yalnız fast-forward) serveri yenidən başladır. Düşən serveri də yenidən başladır.
> - Cloud sessiyası kompüterə qoşula bilmədi. Quraşdırmanı sahibin kompüterindəki yerli Claude sessiyası edir, əmrləri biz veririk. Tunnel tokenini heç vaxt istəmə.
> - 2026-12-22: kompüterin vəziyyəti yoxlanıb, subdomen və tunnel hazırdır, xidmət **3500** portuna yönəlib və orada qalır (Python 3.14, PowerShell 5.1). Subdomen və qalan detallar söhbətdədir: repo açıqdır, bura yazma.
> - Skript real Windows-da sınanır: `tests/windows/server_smoke.ps1`, workflow «Windows server». İlk işlətmə qüsur tapdı: `Stop-ScheduledTask` serveri dayandırmırdı və ikinci server eyni portda açılırdı. Düzəldi (`-Stop`, Windows-da `SO_REUSEADDR` yoxdur).
> - Sonra: sahib yerli sessiyada quraşdırır, sən `https://SUBDOMEN/healthz`-i buradan yoxlayırsan.
>
> **CI (2026-12-22).** `main` 4 dekabrdan qırmızı idi (Windows işi və bandit), lokal testlər isə yalnız Linux-da işlədiyi üçün görünmürdü. `b79c547` düzəltdi: iki workflow da yaşıldır, müstəqil yoxlanıb.
> - Qayda: hər `main` push-undan sonra GitHub Actions-ı da yoxla (`gh api repos/MrHerc/AzTU-Zeka/actions/runs?branch=main`), lokal dəst kifayət deyil.
> - CI indi Python 3.14-ü və bütün brauzer testlərini də işlədir (əvvəl 206-dan 112-si heç vaxt işləmirdi).
> - `b79c547` `main`-də Windows işində yenə düşdü: bir sınaqda keçən, o birində düşən real yarış xətası idi. Bir yaşıl nəticə təsadüfi ola bilər.
> - Tapılan və düzələn (hər birinin testi köhnə kodda düşür, `course_tool` istisna): ikiqat klik 500 verirdi (`news_save`, `course_tool`), tədbirin sonuncu yerini iki nəfər tuturdu (`news_rsvp`), limitdən artıq yükləmədə cavab əvəzinə bağlantı kəsilirdi (`web.py`, `_linger`).
> - Qayda: «oxu, sonra yaz» yerinə əvvəl yazan əmr (kilidi o götürür), sonra yoxlama.
> - Windows işi üç hissədədir, Python 3.14 ilə.
> - `c381b9f`: CI-nin 12 işi də yaşıldır.
> - **Yarış auditi (bitdi):** eyni anda iki sorğuda 27 yer səhv işləyirdi (cədvəldə otaq toqquşması, jurnal, administratorlar), üstəlik testdə cəhd limiti və iş saatlarının təsdiqi. Hamısı düzəldi, rəyin tapdıqları da. Testin cavabları indi serverdə saxlanılır (`PUT /api/attempts/{id}/answers`, miqrasiya `0262`, iş `quiz.finish`). Müstəqil yoxlama kodda səhv tapmadı; budaq iş budağına birləşdi.
> - Birləşmədə düzələnlər: sessiya başqa yerdə bitəndə səhifə saniyədə təxminən 50 sorğu göndərirdi (`core.js`, 401); pəncərə fokusu yazan adamın əlindən alırdı (`modal()`); cədvəl dəyişəndə dekanlığın şərhi itirdi. İki test təsadüfən düşürdü: `test_push_api` (256-da 1) və düsturun vaxtı.
>
> **Yeni mərhələ (2026-12-21 axşam, sahibin tapşırığı: «Hamısını qur, AI tutordan başla, qalan kiçik qeydləri də tamamla»).**
> - Model bölgüsü əvvəlki kimidir:
>   - qərarlar və axın: Sonnet;
>   - plan və təhlükəsizlik: Fable;
>   - tikinti, rəy, təkzib, düzəliş və qəbul: Opus. Təhlükəsizlik rəyini Fable aparır.
> - Skript: `/root/.claude/projects/-home-user-AzTU-Zeka/24f86abd-a307-5440-b233-35fa8609f137/workflows/scripts/program-build-v2-wf_ad43d0d5-00d.js`. Arqumentləri bu sessiyanın Workflow çağırışlarındadır. Baza `9aee4f5`-dir. Hər proqramın öz budağı və worktree-si var: `.claude/worktrees/<key>`.
> - **1-ci dalğa (bitdi):**
>   - `tutor`, Task 51: miqrasiyalar 0510–0519, portlar 5500–5509; run `wf_ad43d0d5-00d`, tapşırıq `w0ohkwskh`. **Bitdi: PASS (ACC-T1 düzəlişi `9abf88d`), iş budağına birləşdi (aşağıda).**
>   - `messaging`, Task 52: miqrasiyalar 0520–0529, portlar 5520–5529; run `wf_241aa45e-bb3`, tapşırıq `waj0bmuyv`. **Bitdi: PASS, main-ə birləşdi (aşağıda).**
>   - `cleanup`: test sırası, universitet yük testindəki 503-lər, `--fail-on-errors`; portlar 5540–5549; run `wf_bdb4cdcb-a39`, tapşırıq `wm2si94wt`. **Bitdi (2026-12-22 01:05 Bakı): ayrıca yoxlandı, working branch-ə və main-ə birləşdi (`839c705`).**
> - **Tutor və mesajlaşma `main`-dədir: `386cdf0` (2026-12-22). Birləşmədən sonra tam dəst brauzerlə: 4035 keçdi, 0 düşdü.**
> - **2-ci dalğa (2026-12-22 12:29 UTC-də sahibin sözü ilə yenidən başladı; `main` `33e2de4` hər iki budağa birləşib; skriptlər `program-build-v3-content.js` və `program-build-v3-student.js`, arqument lazım deyil, `resumeFromRunId` ilə davam edir; content D, student B4 hissəsindədir, hər birində beş hissə var; baza `386cdf0`):**
>   - Sahib deməyincə yenidən başlatma. Hər ikisinin işi budağına push olunub, commit olunmamış heç nə yoxdur.
>   - `content`: A, B, C partiyaları bitib (`eeace91`), D qalır. `student`: B1–B3 bitib (`87d72a6`), B4 qalır. Sonra hər birində rəy, təkzib, düzəliş, yekun qəbul.
>   - Davam: `Workflow({scriptPath, resumeFromRunId, args})`. `args` `workflow-args.json`-dadır (scratchpad), itibsə sessiya jurnalından götür.
>   - `content`, Task 53: müəllimin laboratoriya, konspekt və metodik vəsait köməkçisi; miqrasiyalar 0530–0539, portlar 5560–5569; run `wf_ec6651f1-1f1`, tapşırıq `wh3h399nq`; **Bitdi (2026-12-22): qəbulda yalnız ACC-C-1 (fokus) açıq idi, birləşmədə düzəldi (`core.js` `modal()`).**
>   - `student`, Task 54: tələbə köməkçisi, həftəlik plan, risk xəbərdarlığı; miqrasiyalar 0540–0549, portlar 5580–5589; run `wf_d8bbdcd7-a95`, tapşırıq `wr971umze`. **Bitdi: PASS (`d297f05`, CI 12/12), `main`-ə birləşdi (2026-12-22).** Müəllimin cədvəlindəki köhnə səhv (başqa həftəyə köçürülən dərs köhnə vaxtında da görünürdü, `week_of`) düzəldi.
>   - Hər biri bitəndə: `acceptance.md` PASS → iş budağına birləşdir, tam dəst (brauzerlə), `main`-ə push; FAIL → Opus düzəliş + ayrıca yoxlama.
> - **Birgə qəbul (2026-12-22 18:00 UTC-dən gedir):** Task 53 `main`-dədir (`071ea8b`, CI və Security yaşıl). Bütün proqramların birgə gedişi: budaq `claude/tender-meitner-avsvvh-accept` (worktree `.claude/worktrees/accept`), run `wf_8c5b1ae6-772`, skript `joint-acceptance-wf_8c5b1ae6-772.js`, portlar 5600–5649; 4 gediş → təkzib → düzəliş → son yoxlama, hesabat `docs/review/joint-acceptance-2026-12-22.md`. 58 tapıntıdan 57-si təsdiqləndi, düzəliş `ea79010`; onun ayrıca rəyi run `wf_fda4a3ea-2a3`. Bitəndə: iş budağına birləşdir, CI, `main`, axın səhifəsi, sahibə xəbər.
> - **Sonda:** hər proqramı `main`-ə birləşdir (birləşdirmədən sonra tam test dəsti), sonra ümumi brauzer qəbulu.

> **Tədris materialları proqramı (Task 53, 2026-12-22).** Budaq `claude/tender-meitner-avsvvh-content` (worktree `.claude/worktrees/content`), baza `386cdf0`, sonra `main` birləşdirilib. A–E paketləri bitib.
> - Planlar `docs/plans/content/`-dadır: `decisions.md`, `final-plan.md`, `security-amendments.md`, `acceptance.md`.
> - Kod: `backend/zeka/modules/content/`. Miqrasiyalar 0530–0532. Ekranlar: `teaching-docs.js`, `teaching-doc-editor.js`, `teaching-docs-review.js`.
> - Demo: FİZ-1103-də dərc olunmuş sillabus və üç sənəd (`content/teaching-docs.json`), `docs/DEMO.md` §15.
> - Miqyas: `tools/queryplan.py` ssenarisi `content`, 2 000 sənəd, 20 000 versiya, tam skan yoxdur.
> - Açıq qalan: bir fəndə dərc olunan material (sənəd də) axtarışın söz çəkilərini bütün fənlərdə dəyişir (BM25 idf ümumidir). «Mənbə yoxdur» həddi buna həssasdır. Bu, proqramdan əvvəl də belə idi.
> - Açıq qalan: real provayderlə yoxlama yoxdur, yalnız saxta server.

> **Mesajlaşma proqramı (Task 52, 2026-12-22).** Budaq `claude/tender-meitner-avsvvh-messaging` (worktree `.claude/worktrees/messaging`), baza `9aee4f5`. B1–B5 bitib.
> - Planlar `docs/plans/messaging/`-dadır: `decisions.md`, `final-plan.md`, `security-amendments.md`, `acceptance.md`.
> - Kod: `backend/zeka/modules/messaging/`, qəbul saatları `modules/qa`-da. Miqrasiyalar 0520–0524.
> - Ekranlar: `frontend/js/inbox.js` və `office-hours.js`. Runbook: `docs/runbooks/messaging-moderation.md`.
> - Ölçülər `docs/perf/messaging.md`-dədir. 200 000 mesajda skan yoxdur. `chat` ssenarisi 300 istifadəçi ilə 300 s işlədi: xəta 0, itmiş mesaj 0.
> - Demo `content/messaging.json`-dan səpilir: `docs/DEMO.md` §12.
> - Proqramdan kənar bir düzəliş var: müəllimin Radar nişanı artıq sorğuda analizi hesablamır, `radar.summary` işinin `radar_course_high` ayarını oxuyur.
> - Yekun qəbul PASS (`acceptance.md`, HEAD `97a4fd6`): rəyin 21 tapıntısından 20-si təsdiqləndi, hamısı düzəldi. 2026-12-22-də iş budağına və `main`-ə birləşdi.

> **Tutor proqramı (Task 51, 2026-12-22).** Budaq `claude/tender-meitner-avsvvh-tutor` (`.claude/worktrees/tutor`), beş paket (A–E) push olunub.
> - AI tutor: `modules/ai` (provayder adapteri, limitlər, istifadə, hadisələr, analitika), hibrid axtarış və lövbərli sitatlar, Sokratik nərdivan, imtahan/test bloku, açıq tapşırıqda yalnız ipucu, müəllimin anonim analitikası, admin «AI tutor və model», həftəlik `ai.digest`.
> - Keyfiyyət: `tools/eval_tutor.py tests/eval/tutor_az.jsonl` (94 sual) CI-də işləyir, baza `docs/perf/tutor-eval.md`. Təhlükəsizlik: `tests/security/test_tutor_security.py`.
> - Operator: `docs/runbooks/ai.md` (öz serverdə model, `ZEKA_LLM_LOCAL`, `ZEKA_EXTERNAL_LLM`, açarın yeri, prodda açmazdan əvvəl əl yoxlaması). Qəbul: `docs/plans/tutor/acceptance.md`.
> - Açıq qalanlar: real provayderlə yoxlama (yalnız saxta server), `hints_only` leksikdir, Windows-da PDF uşaq prosesinin yaddaş həddi yoxdur.
> - Yekun qəbul PASS (`acceptance.md`, ACC-T1 düzəlişi `9abf88d`). 2026-12-22-də mesajlaşmadan sonra iş budağına birləşdi. Demo: `docs/DEMO.md` §13.
> - Birləşmədə iki proqram yan-yana qaldı: işlər (`ai.*` və `messaging.*`), marşrutlar, menyu (admin «AI tutor və model», tədris hissəsi «Mesaj şikayətləri»), a11y ekranları, sorğu planı ssenariləri (`messaging`, `tutor`). Miqrasiyalar toqquşmur: 0510–0513 və 0520–0524. `main`-ə push tam dəst keçəndən sonra.

> **Tələbə köməkçisi (Task 54, 2026-12-22).** Budaq `claude/tender-meitner-avsvvh-student` (`.claude/worktrees/student`), B1–B5 push olunub.
> - Planlar `docs/plans/student/`-dadır: `decisions.md`, `final-plan.md`, `security-amendments.md`, `acceptance.md`.
> - Kod: `backend/zeka/modules/planner/`, ekran `frontend/js/week.js`. Miqrasiyalar 0540–0542. İşlər: `planner.warnings`, `planner.sweep`, `planner.digest`.
> - Ölçülər `docs/perf/planner.md`-dədir. Demo: `docs/DEMO.md` §14 (`aysel`, `s030`, `s109`, `fidan`).
> - Universitetin iki açarı var (`tenant.planner`): `notices` (susmaya görə açıq) və `model` (bağlı).
> - Sahibin təsdiqini gözləyən mətn: «keçid üçün imtahandan N bal lazımdır» xəbərdarlığı (S3).
> - Növbəti addım: rəy, təkzib, düzəliş və müstəqil qəbul, sonra `content` ilə birləşmə (ortaq fayllar: `core/tenant.py`, `core/security.py`, `legacy/store.py`, `legacy/periodic.py`, `tools/queryplan.py`, i18n).

Vəziyyət dəyişəndə bu faylı yenilə, commit et və `claude/tender-meitner-avsvvh`-a push et.

## 1. Sahibin qaydaları

- Cavablar Azərbaycan dilində, qısa cümlələrlə yazılır. Hər cavab iki şeylə bitir: nə yoxlanmayıb və qalan risk nədir.
- Sahibin icazəsi «sərbəstsən»dir: iş budağına, `main`-ə və ehtiyat budaqlara push etmək olar. Force-push, tag və PR birləşdirmək üçün yenə soruşmaq lazımdır.
- **Qənaət rejimi aktivdir** (2026-12-21). Sahib token xərcini azaltmağı istədi. Qaydalar:
  - proqram üzrə qəbul dövrləri yoxdur, iş ardıcıl gedir;
  - hər addımda tam test dəsti bir dəfə işləyir;
  - kosmetik qüsurlar bir paketdə düzəlir və əlavə yoxlama dövrü açılmır;
  - qəbulu yalnız təhlükəsizlik və funksional qüsur dayandırır.
- Model bölgüsü sahibin istəyidir:
  - plan: Fable;
  - təhlükəsizlik: Fable («Mythos» yoxdur, sahibə deyilib);
  - qərarlar və axın, həmçinin qənaətdə brauzer yoxlaması: Sonnet;
  - əsas iş: Opus.
- Açıq qərarlarda real praktikada tətbiq olunanı seç. Hansı seçimi etdiyini sahibə de.
- Heç vaxt yazma: Render giriş kodu (`ZEKA_ACCESS_CODE`), `infra/.env`, `infra/secrets/`, sahibin e-poçtu, Forma №3-ün real faylları. Commit və PR-da model adı olmasın.
- Commit trailer-i:
  ```
  Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01B4Uw6xSbNQVAWJJdUbD22x
  ```

## 2. Budaqlar

| Budaq | Vəziyyət |
|---|---|
| `main` | `dc8ec9f`. Render bunu deploy edir (zeka-aztu.onrender.com), canlıdadır. `810d54e`-nin əcdadıdır |
| `claude/tender-meitner-avsvvh` (iş budağı, `/home/user/AzTU-Zeka`) | `810d54e` + bu fayl |
| `claude/tender-meitner-avsvvh-syllabus` | `d4124fe` son. Daha işlənmir |
| `claude/tender-meitner-avsvvh-integrity` | `fe6d9a9` son. Daha işlənmir |
| `claude/tender-meitner-avsvvh-classroom` | `a9785e4` (WIP) son. Daha işlənmir |
| `claude/tender-meitner-avsvvh-merge` (`.claude/worktrees/merge`) | **Bütün iş indi buradadır.** Üç proqram birləşib |

Proqramların üçü də `810d54e`-dən başlayıb. Planlar `docs/plans/<key>/`-dadır:
- `decisions.md`
- `final-plan.md`
- `security-amendments.md`
- `acceptance.md`

## 3. Nə tamdır

### Sillabus (Task 25+, miqrasiyalar 0251–0255)

- Axın: layihə → təqdim → kafedra təsdiqi (protokolla) → tədris hissəsinin dərci.
- Çap və QR yoxlaması var: `/verify/syllabus/…`, digest, prod-da «Elektron imza ilə təsdiqlənməyib» möhürü.
- Qeydlər, redaktor, Cədvəlim, icmal və növbə ekranları var.
- Batch layihələri:
  - cavab dürüstdür: məzmunu olmayan fənn «Məzmun gözlənilir» olur;
  - batch-ı başladan nəticəni bildiriş kimi alır;
  - dəyişməyən fənn yenidən növbəyə düşmür.
- Generatorun nəticə cümlələri materialların başlığından qurulur.
- Rəyin 17 tapıntısı düzəlib. Qəbulda Q-1..Q-5 bağlanıb. Q-6 `31e0811` və `d4124fe` ilə düzəlib, amma ayrıca yoxlanmayıb: yekun qəbul onu yoxlayır.
- Son proqram dəsti: 2427 keçdi (`db03916`).

### Bütövlük (Task 49, miqrasiyalar 0490–0499, hamısı tutulub)

- `grade_events` HMAC zənciri: açar bazadan kənardadır, triggerlər yalnız əlavəyə icazə verir, gündəlik kök xaricə göndərilir.
- `integrity.check` 03:00-da işləyir və `manage.py integrity-check` var.
- Bəyanatlar, kilidlər, təkrar imtahan vərəqələri var. Düzəliş üçün iki nəfər və reyestrdə əmr lazımdır. Sxemin surəti saxlanır.
- Admin ayrılığı: admin qiymət yaza bilmir, iki adminli sorğular işləyir.
- Step-up TOTP, parolun özünə-xidmətlə bərpası, audit konteksti, ixrac və filtr, xəbərdarlıqlar var.
- Xarici LLM prod-da bağlıdır, yalnız `ZEKA_EXTERNAL_LLM=1` ilə açılır.
- Rəy düzəlişləri bitib. Q-1 (390 px-də jurnalın yana sürüşməsi) `7150f7b`, `818fecf` və `fe6d9a9` ilə düzəlib, yekun qəbul yoxlayır.
- Son proqram dəsti: 2588 keçdi.

### Classroom (Task 50, miqrasiyalar 0500–0508)

- Web Push saf Python ilə işləyir: 6316 test vektoru, VAPID, service worker.
- İşlərim (çox fayl, versiyalar), Siniflərim, rubrikalar, qaytarma və yenidən işləmə, elanlar var.
- Xatırlatmalar 48 saat, 24 saat və 2 saat qalmış göndərilir; sakit saatlar və gündəlik xülasə var.
- Bənzərlik ipucları, həftəyə bağlama, növbəti semestrə köçürmə, kafedra sayları var.
- CR-ACC-1 bağlanıb: yazılmış mətn tərcümə olunmur.
- CR-ACC-2 (404 mesajları en/ru-da tərcüməsizdir) birləşmə budağında bitirilib, yoxlanır (`1f0a08c`).
- Son proqram dəsti: 2715 keçdi.

### Birləşmə (`claude/tender-meitner-avsvvh-merge`)

- `e96ae83`: sillabus.
- `b189026`: bütövlük. 21 toqquşma həll olunub.
- `7f2c5ef`: classroom.
- `6ea3e0f`: tam dəst 3378 keçdi. Yeganə düşən test TX guard-dır, tək işlədiləndə keçir.
- `399d622` və `118db03`: proqramlar arası təhlükəsizlik düzəlişləri. Qapılar keçib, tam dəst burada işləməyib:
  - MRG-SEC-1: classwork balı zəncirdə və gecə yoxlamasındadır;
  - MRG-SEC-2: vahidin qrupu dəyişəndə xəbərdarlıq gedir;
  - MRG-SEC-3: dərc olunmuş balı classwork ilə dəyişmək üçün yazılmış səbəb tələb olunur;
  - MRG-SEC-4: classwork-dakı imtinalar iz qoyur;
  - MRG-SEC-5: balı olan fəndə sillabus dərci step-up istəyir;
  - MRG-SEC-6: push-da ad yoxdur;
  - MRG-SEC-7: `subject_id` INVENTORY-dədir;
  - MRG-SEC-8: qiymət bildirişində yalnız minimum məlumat var.
- Bunların ardınca birləşməyə gətirilənlər:
  - `d663e18` və digərləri: proqramların son düzəlişləri;
  - `1f0a08c`: CR-ACC-2.

## 4. İndi nə işləyir

**finish-portal-economy**
- Workflow: tapşırıq `wzxpu1f9x`, run `wf_c4a8b7b5-e62`.
- Skript: `/root/.claude/projects/-home-user-AzTU-Zeka/24f86abd-a307-5440-b233-35fa8609f137/workflows/scripts/finish-portal-economy-wf_c4a8b7b5-e62.js`. Arqument yoxdur.
- Addımlar:
  1. Proqramların son düzəlişləri gətirilir və CR-ACC-2 bitirilir (Opus). Tam dəst işləyir.
  2. İki yoxlama paralel gedir:
     - təhlükəsizlik (Fable, port 5910);
     - brauzer qəbulu (Sonnet, port 5920, 5930-da prod smoke): az/en/ru × 1440/390, bütün rollar.
  3. Bütün tapıntılar bir paketdə düzəlir (Opus). Tam dəst işləyir.
  4. Yalnız düzəldilən yerlər yenidən yoxlanır və `docs/plans/acceptance-final.md` yazılır (Sonnet). Kosmetik qüsur qəbulu dayandırmır.

Ehtiyat yoxlama: `trig_01Dv7ACoLap9qDSZTGVkvDvf`, 2026-12-21 08:40 UTC-də işləyir. Təxminən 2 saatdan bir yenidən qurulur.

## 5. Nə boşdur (qalan iş)

1. Workflow bitsin. `docs/plans/acceptance-final.md`-də qərarı oxu.
2. PASS olsa, çıxış:
   - iş budağına bu fayl əlavə olunduğu üçün fast-forward alınmır. Merge et:
     ```bash
     cd /home/user/AzTU-Zeka
     git fetch origin
     git merge --no-ff origin/claude/tender-meitner-avsvvh-merge
     ```
     Toqquşma olmamalıdır: `docs/handover.md` yalnız bu budaqdadır.
   - `ruff`, `mypy` və `i18n stats` işlət, sonra `git push origin claude/tender-meitner-avsvvh`.
   - `main`: `git push origin claude/tender-meitner-avsvvh:main`. Fast-forward olur, çünki `dc8ec9f` əcdaddır.
3. Render-i yoxla. Pulsuz planda deploy bazanı sıfırlayır və demo yenidən seed olunur.
   - `https://zeka-aztu.onrender.com/healthz` açılmalıdır.
   - Yeni ekranlar açılmalıdır: Siniflərim, İşlərim, sillabus icmalı, bütövlük xəbərdarlıqları.
   - Giriş kodu sirdir, heç yerə yazma.
4. Sahibə Azərbaycan dilində qısa hesabat ver: nə hazırdır, nə yoxlanmayıb, risk nədir.
5. FAIL olsa: təhlükəsizlik və ya funksional bəndlər üçün bir Opus düzəliş agenti işlət, yalnız onları yenidən yoxla, sonra 2-ci addım.

### Sahibin qərarını gözləyənlər (kodla bağlanmır)

- Hosting və HA qəbulu, server, T0.
- Sənədlərin hüquqi statusu və ASAN İmza.
- İlk gün inteqrasiyaları: SSO və köhnə sistemlərin ixracı.
- Qeyd sahibi: variant A.
- Pen test vaxtı.
- Task 44 (release v1) sahibin girişlərini gözləyir: `docs/runbooks/release-v1.md`. Checkpoint F qapısı keçilməyib.
- Render giriş kodunu dəyişmək tövsiyə olunub. Kod söhbətdə paylaşılıb.

### Bilinən, düzəldilməyən müşahidələr

- Sillabusun nəticə cümlələri qaydalı şablondur, məs. «… üzrə alınan nəticələri yoxlayır». Müəllim redaktə edir.
- Demoda fənn adları bildirişdə yazıldığı kimi gəlir (`Lit`), səhifədə isə tərcümə olunur.
- `manage.py jobs status` 30 saniyəlik job-ları «every 0 min» kimi göstərir. Bazadan qalıb.
- Bağlandı (2026-12-21): universitet datasında 503-lər. Səbəb tək prosesdə job runner-in thread-i idi: GIL-i handler-lərdən alırdı. İndi öz prosesidir. Ölçmələr: `docs/perf/baseline.md`. `--fail-on-errors` 5xx-də 1 qaytarırdı; çıxış kodu `| tail` ilə itirdi. İndi imtahanın lövhə xətalarını da sayır və səbəbi yazır.
- Rəyin «itmiş məqsəd» yoxlaması qənaətə görə ayrıca aparılmadı. Onu tam dəst və brauzer qəbulu əvəz edir.

## 6. Bərpa qaydası

- **İstifadə limiti dolsa:**
  1. Worktree-də commit olunmamış işi WIP kimi commit et və push et.
  2. Düşən agent çağırışının prompt-una WIP haqqında qeyd əlavə et.
  3. Limit yenilənəndə `Workflow({scriptPath, resumeFromRunId})` ilə davam et.
  - Həftəlik limit 2026-12-20 10:00 UTC-də dolmuşdu, 18:00 UTC-də yeniləndi.
- **Konteyner dəyişsə:**
  1. Worktree-ləri push olunmuş budaqlardan yenidən yarat: `git worktree add .claude/worktrees/merge claude/tender-meitner-avsvvh-merge`.
  2. Skriptləri və arqumentləri sessiya transkriptindən bərpa et: `/root/.claude/projects/-home-user-AzTU-Zeka/24f86abd-a307-5440-b233-35fa8609f137.jsonl`.
- **Fact-Forcing Gate hook:** ilk Bash-dan, dağıdıcı əmrdən və faylın ilk redaktəsindən əvvəl faktları yaz, sonra eyni əmri yenidən göndər.
- **TX guard testləri** ortaq maşında yükə görə düşə bilər (200 ms CPU). Testi tək işlət, həddi heç vaxt dəyişmə.
- **i18n toqquşmaları:** yaradılan faylları (`i18n/source`, `frontend/locales`, `backend/zeka/core/locales`) əllə birləşdirmə. `extract`, sonra `build`. `matrix.json`-u `python tests/security/test_authz_matrix.py` ilə yenidən yarat.
- **Portlar:** birləşmə və qənaət işləri 5800–5999 istifadə edir.

## 7. Artefaktlar

- **İş axını səhifəsi (sahib baxır):** https://claude.ai/artifact/WDM37Bwer3j77z8A1xt24y.
  - Fayl: `/tmp/claude-0/s/806723227989/scratchpad/zeka-flow.html`. Fayl itibsə, onu `Artifact read url` ilə bərpa et.
  - Hər addımdan sonra `steps` massivini və «Yenilənib» sətrini dəyiş, sonra eyni fayl yolu ilə yenidən yay.
- Təqdimat: https://claude.ai/artifact/MKsysiX9xa8AEdaKJWYCFF
- Sillabus axını: https://claude.ai/artifact/M91YDdQESZWwmHtPA9vMkB
- Prod hazırlıq siyahısı: `docs/review/prod-readiness-2026-12-06.md`
- Sillabus planı: `docs/plans/syllabus-plan-2026-12-06.md`
- Web Push spike-ı: `docs/plans/classroom-push-crypto-spike-2026-12-06.md`
