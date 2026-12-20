# Program «integrity» (Task 49): yekun plan

Tarix: 2026-12-17. Baza: `0a98eec` (`claude/tender-meitner-avsvvh-integrity`). Girişlər: `docs/review/prod-readiness-2026-12-06.md` (bölmə 2 və 4), `docs/plans/integrity/decisions.md`. Bu sənəd planın yenidən yoxlanmış son halıdır: `decisions.md` ilə fərq olan yerdə bu sənəd əsasdır (fərqlər §1.3-də).

## 1. Yoxlama: girişlər koda qarşı

### 1.1 Zəifliklər (hər biri kodda açılıb; ✔ = canlı təkrarlandı, demo bazada müvəqqəti testlə)

| # | Kodda səbəb | Nəticə |
|---|---|---|
| V1 | `journal/service.py:305` kilid yalnız `exam_locked` olanda; `:319` səbəb ≥ 3 simvol; onlayn imtahan xanası (`grades.exam_id`) cədvəl bağlanana qədər əl ilə yazılır, imtahan zəncirinə hadisə düşmür | kodla təsdiq |
| V2 | `journal/service.py:305`: kilid yalnız `kind == "exam"` xanasına baxır; qalan komponentlər açıqdır | kodla təsdiq |
| V3 | `journal/repo.py:277-282`: `exam_locked` `g.exam_id IS NOT NULL` tələb edir; kağız imtahan heç vaxt kilidlənmir | ✔ 200, səbəb «xxx» |
| V4 | `exam/service.py:864-898`, `:888` əmr üçün yeganə şərt rəqəm; `exam/routes.py:207` tək `office` | kodla təsdiq |
| V5 | `tenant/routes.py:24-26` → `refresh_all_finals`; `tenant/service.py:80` və `core/tenant.py:83-86` hissəli dəyəri `DEFAULTS` ilə birləşdirir | ✔ `{"pass_mark":51}` 200; komponent sayı 1; yekun 18.5 → 1.0; `grade_changes`-də iz yox |
| V6 | `perms.py:36` (`journal.correct` = dept_head, admin); `journal/service.py:27-35`, `:229`; `identity/routes.py:88,161`; `identity/service.py:79-86,209-213` | ✔ admin bal yazdı (200), davamiyyəti dəyişdi (200) |
| V7 | `integration/domain.py:90` `grades` və `attendance-opening` `CLI_KINDS`-də deyil; `integration/routes.py:22`; `importer.py:693-699` kilidə baxmır, `integration/repo` ilə birbaşa yazır | ✔ ekran idxalı 200 (dry run); yazı yolu kodla |
| V8 | `journal/domain.py:31`: siyahıdakı hər kəs susmaya görə `present` | ✔ 15 qayıbdan 1-i düzəldildi, 14-ü silindi |
| V9 | `journal/repo.py:146` `scope_type is None` hər şeyi örtür; `identity/routes.py:196-213` əhatəsiz qrantı qəbul edir | ✔ əhatəsiz `dept_head` qrantı 200 |
| S1 | `learning/repo.py:17-19`, `learning/service.py:78-87`: fənnin istənilən müəllimi bütün göndərişləri oxuyur. Qiymətləndirmə `journal.write_cell` → `_writable`-da rədd olunur (403), oxu isə açıqdır. `journal/service.py:166-168`: seminar müəllimi bütün qrupların bal cədvəlini də oxuyur | kodla təsdiq |

### 1.2 Girişlərdə olmayan, kodda tapılan boşluqlar

| # | Nə | Harada | Planda |
|---|---|---|---|
| N1 | Sillabusun «xüsusi icazə» ilə təkrar dərci fənnin sxemini dəyişir və yekunları yenidən hesablayır. V5-in fənn səviyyəsində variantıdır | `syllabus/service.py:199-212` | I-15 |
| N2 | Admin öz IdP kimliyini başqa hesaba bağlayıb SSO ilə həmin hesaba girə bilər. SSO ayarında `issuer` dəyişmək bütün SSO hesablarını verir | `identity/routes.py:337`, `tenant/service.py` `sso` | I-17 |
| N3 | Cədvəli admin və tədris hissəsi də bağlayır; imtahana istisnanı admin verir | `exam/routes.py:64,202` | I-04, I-11 |
| N4 | İmtahan modulunda yenidən qiymətləndirmə yolu yoxdur. V1-i bağlayanda müəllimin qanuni yolu qalmır | `exam/service.py` (axtarış: boş) | I-13 |
| N5 | Kağız imtahanın təkrar imtahanı üçün yol yoxdur: bağlanmış cədvəldən sonra hər təkrar imtahan «əmrli düzəliş» olardı. Praktikada təkrar imtahanın öz vedomostu var | `journal/service.py:549-575` yalnız onlayn | I-12 |
| N6 | Admin fənnin və ya vahidin müəllimini dəyişib başqa hesabla bal yazdıra bilər | `directory.manage` (`perms.py:23`) | I-23 (xəbərdarlıq) |
| N7 | Admin açıq imtahanın siyahısındakı tələbəyə müvəqqəti parol verib onun yerinə imtahana girə bilər | `identity/service.py:79` | I-17 |
| N8 | `exam/repo.py:338` apellyasiyanın istifadəsini `grade_changes.reason LIKE` ilə yoxlayır | — | `grade_changes` qalır, append-only olur (I-02) |
| N9 | Dərsin ləğvi və ya köçürülməsi davamiyyət saatını, o da yekunu dəyişir | `timetable.manage` | bağlanmış sətir dondurulur (I-11); semestr bağlıdırsa dərs dəyişmir (I-15) |
| N10 | Ekrandan `users` idxalı ilə admin yeni işçi hesabı yarada bilər | `integration/routes.py:22` | I-17: ilk giriş vasitəsi iki adminli axınla; xəbərdarlıq |

### 1.3 `decisions.md`-də düzəlişlər

1. **Qərar 6 (sxem surəti semestr üzrə) yetərli deyil.** Fənnin sxemi `courses.grading`-dədir (dərc olunmuş sillabusdan), universitet yalnız keçid balı, şkala və imtahan minimumunu verir (`journal/service.py:218-223`). Surət iki səviyyəlidir: semestr sətri (universitet qaydaları + davamiyyət qaydaları) və fənn sətri (tam effektiv sxem). I-15.
2. **Qərar 20:** yeni «universitet» əhatə növü lazım deyil. Kodda `academic_office` üçün əhatəsiz qrant artıq «bütün universitet» deməkdir (`legacy/common.py:273-274`, `timetable/repo.py:476`). Dəyişən yalnız budur: `dept_head` və `office` üçün əhatəsiz qrant yazılmır və heç nə örtmür.
3. **Qərar 12–13:** bağlama vahidi fənn × qrup × **cəhd** (`attempt_no`). Bağlamadan əvvəl müəllim cədvəli **təhvil verir** (imza əvəzi); dekanlıq yalnız təhvil verilmiş cədvəli bağlayır və ya qaytarır. Onlayn imtahan üçün də eynidir.
4. **Kilid bazada da durur.** Yalnız xidmət kodunda yoxlama idxalı və gələcək kodu tutmur. `grade_locks` cədvəli + `grades`, `final_grades`, `attendance`, `attendance_opening` üzərində triggerlər: kilidli sətrə istənilən yazı `ABORT`. Düzəliş və təkrar imtahan kilidi eyni tranzaksiyada açıb-bağlayır və bunu zəncirə yazır.
5. **B8 ilkin baza:** davamiyyət üçün sətir başına hadisə ağırdır (universitet miqyasında ~2.7 mln). Davamiyyət hadisəsi **dərs üzrədir** (dəyişən qeydlərin xəritəsi); baza hadisəsi dərsin tam xəritəsidir. Bal və yekun xana üzrədir.
6. **C bölməsi (S1):** `learning/service.py` classroom proqramının faylıdır. Əhatə funksiyası `journal.service.scope_students(c, user, course_id)` olur (mövcud `_writable`-ın açıq forması); `learning.service` onu bir sətirlə çağırır. Toqquşma səthi: 4 kiçik düzəliş (§5).
7. **B6 step-up:** SSO ilə girən və lokal TOTP-si olmayan işçi step-up edə bilmir. Cavab 403 `step_up_enroll`: əvvəlcə TOTP qoşulur. Step-up marşrutları üçün lokal TOTP məcburidir.
8. **B7:** iki adminli axına `sso_link` və `sso_settings` də daxildir (N2). Tələbəyə müvəqqəti parol tək adminlə qalır, amma: açıq imtahanın siyahısındakı tələbəyə 409 (N7); saatda ≥ 10 olsa xəbərdarlıq; hesab sahibinə həmişə bildiriş.
9. **Qərar 15:** onlayn imtahan balı üçün `POST /api/exams/{id}/scores/{sid}/regrade` əlavə olunur (N4). Cədvəl bağlandıqdan sonra `exam.change_score` (V4) silinir: yol yalnız düzəliş axınıdır.
10. **Yoxlama 4 (yekunların yenidən hesabı):** bağlanmış sətir canlı davamiyyətdən yox, bağlama anında dondurulmuş dəyərdən yoxlanır. Açıq sətir canlı hesablanır.
11. **Açar:** `grade_events.kid` sütunu ilə açar dəyişdirilə bilir (fayl: `kid:hex` sətirləri, sonuncu imzalayır, köhnələr yoxlayır).
12. **Audit ixracı** sorğunun içində deyil: `audit.export` işi (30 s) `audit.id > kursor` sətirlərini zəncirli JSONL-ə və syslog-a yazır. Çökmədə itki olmur, sorğu yavaşımır.
13. **Admin və dərs cədvəli:** `timetable.manage` admində qalır (texniki əməliyyat). Admin əməlinin nəticəsində yekun dəyişərsə `final` hadisəsi «admin aktoru» qaydasına düşür (kritik xəbərdarlıq).

Sınana bilməyən meyar qalmayıb: saat və gün qaydaları `clock.now` yamağı ilə, e-poçt outbox sətri ilə, WORM isə «fayl yalnız əlavə rejimində açılır + hər sətir əvvəlkinin hash-ını daşıyır» testi və runbook addımı (`chattr +a` və ya kənar host) ilə yoxlanır.

## 2. Hədəf axın, ekran-ekran

**E1. Müəllim → Qiymət cədvəli** (`frontend/js/journal.js`). Müəllim yalnız öz vahidlərinin qruplarını görür (S1); fənnin əsas müəllimi hamısını. Hər qrupun vəziyyət nişanı: `açıq` → `təhvil verilib` → `bağlanıb`. Yeni bal qaralamadır. «Dərc et» step-up istəyir. Dərc olunmuş balın dəyişməsi: səbəb (≥ 10 simvol, mənasız mətn rədd), step-up, tələbəyə bildiriş. Onlayn imtahan xanası yazılmır: «İmtahan səhifəsində yenidən qiymətləndir» keçidi. «Cədvəli təhvil ver» (step-up): qrupda qaralama və ya boş imtahan nəticəsi qalmamalıdır (bal, «gəlmədi» və ya «buraxılmadı»). Bağlanmış qrupda bütün xanalar yalnız oxunur; «Düzəliş sorğusu» düyməsi (E4).

**E2. Müəllim → Davamiyyət.** Ekran yalnız dəyişən qeydləri göndərir. İlk yazılışda «Qalan hamı iştirak etdi (N nəfər)» açıq təsdiqdir və say serverdə yoxlanır. 48 saatdan sonra kafedra müdiri səbəblə düzəldir və yalnız adı çəkilən tələbə dəyişir. Bağlanmış fənn × qrupun dərsində yazı 403.

**E3. Dekanlıq → Cədvəllər** (`/office/statements`, mövcud `exams.js` siyahısı genişlənir). Fakültəsinin fənn × qrup × cəhd sətirləri: vəziyyət, təhvil tarixi, gecikmə. Əməllər: «Bağla» (step-up; QR-lı «İmtahan-qiymət cədvəli», bütün sətir kilidlənir), «Qaytar» (qeydlə), «Təkrar imtahan vərəqi aç» (tələbələri seçir: susmaya görə F və gəlməyənlər), «Düzəlişlər» (1-ci təsdiq). Başqa fakültə 404.

**E4. Düzəliş sorğusu** (müəllim və ya kafedra müdiri, bağlanmış sətirdə). Xana, yeni dəyər, səbəb, reyestrdən əmr. Vəziyyət zolağı: `sorğu` → `dekanlıq təsdiqlədi` → `tətbiq olundu` / `rədd` / `ləğv` / `vaxtı keçdi` (30 gün).

**E5. Tədris hissəsi → Akademik qeyd** (`/academic/records`): (a) əmr reyestri (nömrə, tarix, növ, mövzu, skan faylı); (b) düzəlişlərin 2-ci təsdiqi (step-up; tətbiq avtomatik); (c) sxem təklifləri və təsdiq; (d) semestri bağla (bütün cədvəllər bağlı olmalıdır; bağlanmamışların siyahısı).

**E6. Tədris hissəsi → Bütövlük** (`/academic/integrity`; leader və admin oxuyur): xəbərdarlıqlar (qayda, ciddilik, aktor, fənn, say; «Qəbul et» qeydlə), son `integrity.check` nəticəsi (7 bənd, hər uyğunsuzluq sətri), gündəlik köklər, **dəftər** (`grade_events` filtri: tələbə, fənn, aktor, növ, tarix; səhifələmə). Dekanlıq və kafedra müdiri dəftəri öz əhatəsində, müəllim öz fənnində görür.

**E7. Admin.** Ayarlar: «Qiymətləndirmə» və «Davamiyyət» bölməsi birbaşa saxlanmır, **təklif** yaradır (tam dəyər; hissəli 400). İstifadəçi səhifəsi: «Müvəqqəti parol», «MFA sıfırla», «SSO bağla» işçi üçün **sorğu** açır; «Sorğular» siyahısında ikinci admin step-up ilə təsdiqləyir. Audit: filtr (istifadəçi, əməl, obyekt, tarix aralığı, IP, sorğu ID), səhifələmə, CSV. Ekrandan bal və açılış saatı idxalı yoxdur.

**E8. Hamı.** Step-up modalı (403 `step_up_required` gələndə açılır, koddan sonra əməl təkrarlanır). Giriş səhifəsində «Parolu unutmuşam». Sessiyalarım: «şəbəkə və ya brauzer dəyişdi» nişanı.

**E9. Tələbə.** Dərc olunmuş bal dəyişəndə bildiriş və e-poçt (fənn üzrə saatda bir, sayla). Qiymət səhifəsində «Dəyişikliklər»: köhnə və yeni bal, tarix, səbəb. Düzəliş tətbiq olunanda ayrıca bildiriş.

**E10. `/verify/{code}`.** Dəyəri dəyişmiş cədvəl və transkript «əvəz olunub» göstərir, yeni sənədin nömrəsi ilə.

**E11. CLI.** `manage.py integrity-check [--json] [--root HEX] [--backup SET]` (0 təmiz, 1 uyğunsuzluq, 2 baza və ya açar yox; `mode=ro`). `manage.py import --kind grades|attendance-opening --by U [--allow-overwrite --reason "..."]`. `manage.py status` admin sayını, açarı, kənar qovluqları və fayl icazələrini göstərir.

**Yazma ardıcıllığı** (hamısı `journal.service`-də): rol → əhatə → kilid → step-up → limit → yazı + `grade_events` + audit + qaydalar, bir tranzaksiyada.

## 3. İşlər

Prioritet: P0 buraxılışı bloklayır; P1 pilotdan əvvəl; P2 pilotla birgə. Hər işin öz testi var; ümumi yoxlama §6-dadır.

### Dəst B1 — təməl: zəncir, admin ayrılması, əhatə

**I-01 (P0) Açar və zəncir.** Fayllar: `backend/zeka/core/ledger.py` (yeni: açarın oxunması, kanonik JSON, `mac(prev, fields)`), `core/config.py`, `backend/run.py`, `legacy/store.py` (`init`). `ZEKA_INTEGRITY_KEY_FILE`; fayl `kid:hex` sətirləri.
- Prod-da açar yoxdursa və ya icazəsi 0400/0600-dən genişdirsə server başlamır, səbəbi yazır (test: alt proses, çıxış kodu ≠ 0).
- Demoda açar `ZEKA_DATA` içində yaranır; `backup` onu arxivə salmır (test: manifestdə yoxdur).
- Eyni sahələr hər Python-da (3.10–3.13) eyni MAC verir (qızıl dəyər testi).

**I-02 (P0) `grade_events` və tək yazma yeri.** Miqrasiya `0490_grade_events.sql`: `grade_events(seq PK, at, kind, actor_id, actor_role, ip, session, request_id, course_id, user_id, component, lesson_id, old, new, reason, ref, kid, prev, mac)`; `UPDATE`/`DELETE` triggerləri; `grade_changes` üçün də append-only triggerlər; `integrity_roots(day PK, seq, mac, sent_at, sink_at)`. Fayllar: `journal/repo.py`, `journal/service.py` (`_event`), `integration/importer.py` + `migration/loaders.py` (bal və açılış saatı `journal.service` yazıçıları ilə), `tests/unit/test_layers.py`.
- Hər yazı növü hadisə verir: `draft, publish, change, exam, regrade, import, attendance, excuse, opening, final, final_drop, scheme, submit, close, retake, correct, baseline` (hər biri üçün test: əməl → 1 hadisə, köhnə/yeni dəyər, aktor, səbəb).
- Qat testi: `grades`, `final_grades`, `attendance`, `attendance_opening`, `grade_changes`-ə yazan SQL yalnız `journal/repo.py`-dədir (icazə siyahısı: `legacy/store.py` və `legacy/radar_seed.py` toxumu; baza hadisəsindən əvvəl işləyir).
- `UPDATE grade_events` və `DELETE` → `ABORT` (test). İki paralel yazı zənciri qırmır (`BEGIN IMMEDIATE`; 2 iş parçası × 200 yazı testi).
- `ZEKA_TX_GUARD` altında 30 xanalı saxlama və 30 qeydli davamiyyət keçir.

**I-03 (P0) İlkin baza.** `journal.service.ensure_baseline(c)` `store.init`-də (toxumdan sonra, `--workers`-də supervisor-da): hadisəsi olmayan hər bal və yekun xanası, hər dərsin qeyd xəritəsi, hər açılış saatı üçün `baseline`.
- Təkrar başlanğıc yeni hadisə yazmır (idempotent). Universitet dəstində müddət ölçülür (`docs/perf/integrity.md`, hədəf < 60 s).

**I-04 (P0) Admin texniki rol (V6, N3).** `core/perms.py`: `journal.correct` = `("dept_head",)`; yeni `journal.close` = `("office",)`, `journal.approve` = `("office","academic_office")`, `orders.manage` = `("academic_office",)`, `integrity.read` = `("academic_office","leader","admin")`, `integrity.ack` = `("academic_office",)`. `journal/service.py`: `may_correct`, `_writable` admini yazıçı saymır (oxu qalır). `exam/routes.py`: `exception` və `close` admindən alınır; `journal/routes.py` `reconcile` admindən alınır.
- Admin üçün bal, davamiyyət, açılış saatı, imtahan balı, istisna, bağlama, təhvil, düzəliş, sxem təsdiqi: hamısı 403 (parametrli test, hər marşrut).
- Admin bal cədvəlini, dəftəri və audit-i oxuyur (200).

**I-05 (P0) Davamiyyət API-si (V8).** `journal/domain.py` `marks_input`, `journal/service.py` `save_marks`, `frontend/js/journal.js`.
- Gövdə: `{"marks": {id: qeyd}, "all_present": N?}`. Adı çəkilməyən tələbə dəyişmir. `all_present` yalnız dərsin heç bir qeydi olmayanda qəbul olunur və N adı çəkilməyənlərin sayına bərabər olmalıdır (əks halda 400).
- V8 testi: 15 qayıbdan 1-i düzəldilir, 14-ü qalır. Köhnə ekran axını (ilk yazılış) işləyir.

**I-06 (P2) Əhatəsiz qrant (V9).** `identity/routes.py` `grant_role`, `journal/repo.py:146`, `0496_grant_scope.sql` (trigger: `dept_head`/`office` üçün `scope_type IS NULL` → `ABORT`), `manage.py status`.
- Əhatəsiz `dept_head`/`office` qrantı 400; mövcud belə qrant heç nə örtmür və `status`-da sayla görünür.
- `academic_office` əhatəsiz qrantı əvvəlki kimi universitetdir (mövcud testlər keçir).

**I-07 (P0) S1.** `journal/service.py`: `scope_students(c, user, course_id) -> set[int] | None` (None = hamısı: əsas müəllim, oxuyan rollar öz əhatəsində). `grade_table`, `grade_log`, `standing` seminar müəlliminə yalnız öz vahidlərinin tələbələrini verir. `learning/service.py`: `submissions`, `submission`, `grade`, `may_read_file` bu əhatədən keçir.
- GJ-101 quruluşunda (mühazirə müəllimi + başqa qrupun seminar müəllimi): seminar müəllimi başqa qrupun göndərişini (siyahı, tək, fayl) və bal sətrini görmür: 404 və ya boş. Əsas müəllim hamısını görür.

**I-08 (P1) Audit konteksti.** `core/reqctx.py` (yeni, `contextvars`), `legacy/common.py` `before()`, `legacy/store.py` `audit`, `core/web.py` (sorğu ID-si, `X-Request-Id` cavab başlığı), `0493_audit_context.sql` (`audit.ip, session, role, request_id`; indekslər `audit(ts)`, `audit(user_id,id)`, `audit(action,id)`; `integrity_alerts`).
- Hər audit və `grade_events` sətrində IP, sessiya izi (id_hash-ın 8 simvolu), aktiv rol, sorğu ID-si var; CLI və iş sətirlərində `role='system'`.
- `audit.ip` `INVENTORY`-də və `data-inventory.md`-dədir (`test_privacy.py`).

**I-09 (P1) Step-up nüvəsi.** `core/web.py` (`Router(..., stepup=False)`), `legacy/common.py` (`before()`-da yoxlama), `identity/routes.py` (`POST /api/auth/step-up`), `identity/service.py`, `0495_stepup.sql` (`sessions.stepup_at`, `sessions.anomaly_at`), `frontend/js/core.js` (modal + təkrar cəhd).
- Prod rejimində `stepup=True` marşrutu təzə step-up olmadan 403 `step_up_required` verir və heç nə yazmır; düzgün koddan sonra 5 dəqiqə işləyir; eyni kod iki dəfə keçmir; rol dəyişəndə və sessiya yenilənəndə sıfırlanır.
- TOTP-siz işçi: 403 `step_up_enroll`. Demo rejimində atlanır (mövcud testlər dəyişmir).
- `matrix.json`-da `stepup` sütunu; `test_authz_matrix.py` onu yoxlayır.

**I-10 (P0) Xəbərdarlıq yazıcısı (minimum).** `modules/integrity/{__init__,repo,service}.py`: `alert(c, rule, severity, actor_id, course_id, subject_id, detail)`; eyni qayda + aktor + fənn saatda bir sətir, sayğacla; alıcılar: universitet əhatəli `academic_office` (tətbiq içi + e-poçt). Qaydaların özü I-23-dədir.
- İki eyni hadisə bir sətir və `count=2` verir; bildiriş bir dəfə gedir.

### Dəst B2 — cədvəl, kilid, düzəliş, sxem

**I-11 (P0) Cədvəlin təhvili və bağlanması (V2, V3).** Miqrasiya `0491_statements.sql`: `grade_statements(id, course_id, group_id, attempt_no, term_id, status, submitted_by/at, closed_by/at, returned_note, document_id, exam_id, UNIQUE(course_id, group_id, attempt_no))`, `grade_statement_rows(statement_id, user_id, …dondurulmuş komponentlər, davamiyyət, cəm, hərf, nəticə)`, `grade_locks(user_id, course_id, component, statement_id, PK(user_id, course_id, component))`, kilid triggerləri (`grades`, `final_grades`, `attendance`, `attendance_opening`). Fayllar: `journal/statements.py` (yeni xidmət), `journal/repo.py`, `journal/routes.py`, `exam/service.py` (`close_statement` buna keçir, imtahan hadisəsi və `exam_statements` sətri qalır), `legacy/periodic.py` (xatırlatma: semestr sonu + 14 gün dekanlığa, + 30 gün tədris hissəsinə), `frontend/js/journal.js`, `frontend/js/exams.js`.
- Marşrutlar: `POST /api/journal/courses/{id}/groups/{gid}/submit` (müəllim, step-up), `GET /api/journal/statements`, `POST /api/journal/statements/{id}/close|return` (`journal.close`, step-up).
- Təhvil: qaralama və ya nəticəsiz tələbə varsa 409 siyahı ilə. Bağlama: yalnız `submitted`; QR sənəd; hər tələbənin bütün komponentləri, davamiyyəti və yekunu kilidlənir.
- V2 və V3 testi: bağlandıqdan sonra istənilən komponentə, imtahan xanasına, davamiyyətə, açılış saatına yazı 403 `statement_closed` (müəllim, kafedra müdiri, dekanlıq, tədris hissəsi, admin). Birbaşa SQL `UPDATE grades` → `ABORT` (trigger testi).
- Qrupunu sonradan dəyişən tələbənin sətri kilidli qalır. Başqa fakültənin dekanlığı 404. Tədris hissəsi və admin bağlaya bilmir (403).
- Bağlanmış sətrin yekunu dərs ləğvindən və ya ayar dəyişməsindən sonra dəyişmir (test).

**I-12 (P0) Təkrar imtahan vərəqi (N5).** `journal/statements.py`, `exam/service.py` (onlayn təkrar imtahanın nəticəsi vərəqə düşür).
- Dekanlıq `POST /api/journal/statements/{id}/retake {student_ids}` ilə cəhd 2 vərəqini açır (yalnız F və ya nəticəsiz tələbə; əks halda 400). Bu tələbələrin yalnız imtahan xanası və yekunu açılır; semestr komponentləri kilidli qalır.
- Müəllim yalnız vərəqdəki tələbənin imtahan xanasına yazır (`attempt_no=2`); təhvil və bağlama I-11 kimi; cəhd 1 sənədi dəyişmir, yeni sənəd çıxır.

**I-13 (P0) Onlayn imtahan xanası (V1, N4).** `journal/service.py` `save_grades`: `exam_id` olan xanaya əl ilə yazı 403. `exam/service.py` + `exam/routes.py`: `POST /api/exams/{id}/scores/{sid}/regrade` (fənnin müəllimi, step-up, səbəb; cədvəl bağlanana qədər) → `exam_events` `score.changed` + `journal.put_exam_score` + kökün göndərilməsi.
- V1 testi: jurnal yolu 403; `regrade` yolu hər iki zəncirdə hadisə verir, `exam-verify` OK, cədvəl sətri ziddiyyətsizdir (points və total uyğun).

**I-14 (P0) Bağlandıqdan sonra düzəliş (V4).** `0491`: `academic_orders(id, order_no, order_date, kind, subject, file_id, entered_by, entered_at, UNIQUE(order_no, order_date))`, `grade_corrections(id, statement_id, user_id, component, old, new, reason, order_id, status, requested_by/at, office_by/at, applied_by/at, rejected_by/at, note, expires_at)`. Fayllar: `journal/corrections.py` (yeni), `journal/routes.py`, `exam/service.py` + `exam/routes.py` (`change_score` və `PUT /api/exams/{id}/scores/{sid}` silinir; apellyasiya düzəliş sorğusunun əsası olur), `legacy/r_services.py` `/verify` + `legacy/store.py` `issue_document` (`documents.superseded_by/at`, `0495`-də), `frontend/js/journal.js`, yeni `frontend/js/records.js`.
- Marşrutlar: `GET|POST /api/academic/orders` (`orders.manage`), `POST /api/journal/corrections`, `POST /api/journal/corrections/{id}/approve|reject|cancel`, `GET /api/journal/corrections`.
- Reyestrdə olmayan əmr, gələcək tarixli əmr, sorğu verənin daxil etdiyi əmr: 400. Sorğu verən, dekanlıq təsdiqçisi, tədris hissəsi təsdiqçisi üç fərqli şəxsdir (eyni şəxs 403). Dekanlıq öz fakültəsini, tədris hissəsi universiteti örtməlidir (404).
- Tətbiq: kilid açılır, bal yazılır, yekun yenidən hesablanır, kilid qayıdır, `correct` hadisəsi, tələbəyə bildiriş, köhnə QR sənədi «əvəz olunub», yeni sənəd; hamısı bir tranzaksiyada (yarımçıq hal testi: xəta → heç nə dəyişmir).
- 30 gün təsdiqsiz sorğu `expired` olur (iş + `clock` yamağı). V4 testi: dekanlıq tək başına bağlanmış balı dəyişə bilmir.

**I-15 (P0) Sxem (V5, N1) və semestrin bağlanması.** `0492_schemes.sql`: `grading_snapshots(term_id, course_id /*0 = semestr*/, scheme, sha256, taken_at, taken_by, PK(term_id, course_id))`, `scheme_proposals(id, section, value, effective_term_id, status, proposed_by/at, decided_by/at, note)`, `academic_terms.closed_at/closed_by`. Fayllar: `journal/schemes.py` (yeni), `journal/service.py` (`course_grading`, `columns`, `refresh_finals`, `refresh_all_finals` surətdən oxuyur), `tenant/routes.py`, `tenant/service.py`, `core/tenant.py` (`problem`: tam dəyər), `syllabus/service.py:209-210` (bir çağırış: `journal.rescheme`), `timetable/service.py` (bağlı semestrin dərsi dəyişmir: bir yoxlama), `frontend/js/admin-settings.js`, `frontend/js/records.js`.
- `PUT /api/admin/settings/grading|attendance` hissəli dəyərə 400 (V5 testi: `{"pass_mark":51}` → 400, yekunlar dəyişmir). Tam dəyər birbaşa saxlanmır: təklif yaranır (202).
- Təsdiq: `POST /api/academic/schemes/{id}/approve` (universitet əhatəli `academic_office`, təklif edəndən fərqli, step-up). Qüvvəyə minmə semestri: dərc olunmuş balı olan açıq semestr 409; bağlı semestr heç vaxt.
- Semestr surəti ilk dərcdə və ya semestr açılanda; fənn surəti fənnin ilk dərcində çıxır. Yekun həmişə surətdən hesablanır: ayar dəyişəndən sonra köhnə semestrin yekunları bayt-bayt eynidir (test).
- `journal.rescheme` (sillabusun xüsusi icazəli təkrar dərci): fənnin bağlanmış cədvəli varsa 409; yoxdursa yeni fənn surəti, `scheme` hadisəsi, hər dəyişən yekun üçün `final` hadisəsi və xəbərdarlıq.
- `POST /api/academic/terms/{id}/close` (step-up): bağlanmamış cədvəl varsa 409 siyahı ilə; bağlı semestrə bal, davamiyyət, dərs dəyişikliyi 403.

**I-16 (P0) Dərc olunmuş balın dəyişməsi və idxal (V7).** `journal/domain.py` (`reason_problem`: ≥ 10 simvol, tək simvolun təkrarı, «yox/xxx/test/-» rədd), `journal/service.py` (tələbəyə bildiriş: fənn üzrə saatda bir, sayla), `integration/domain.py` (`grades`, `attendance-opening` `CLI_KINDS`-ə), `integration/importer.py`, `backend/manage.py`, `frontend/js/admin-import.js`.
- Səbəb «xxx» və «aaaaaaaaaaa» 400. Dərc olunmuş bal dəyişəndə tələbədə 1 bildiriş və outbox sətri; saat ərzində ikinci dəyişiklik yeni bildiriş yaratmır, sayı artırır.
- Ekrandan `grades` və `attendance-opening` idxalı 400. CLI: `--by` məcburidir; kilidli sətir yazılmır və hesabatda `locked` kimi sayılır; dərc olunmuş bal yalnız `--allow-overwrite --reason` ilə əzilir, hər biri `import` hadisəsi və xəbərdarlıq verir (V7 testi).

### Dəst B3 — hesablar: iki admin, parol, limit, sessiya

**I-17 (P1) İki adminli sorğular (V6, N2, N7, N10).** `0494_admin_requests.sql`: `admin_requests(id, kind, target_id, payload, reason, status, requested_by/at, decided_by/at, expires_at)`, `password_resets(id, user_id, token_hash UNIQUE, kind, created_at, expires_at, used_at, ip)`. Fayllar: `identity/service.py`, `identity/routes.py`, `identity/repo.py`, `tenant/service.py` (`sso` bölməsi sorğu ilə), `frontend/js/staff.js` və ya admin istifadəçi səhifəsinin modulu.
- İşçi hesabı üçün `temp-password`, `mfa-reset`, `sso` bağlama və `sso` ayarı: birbaşa 409 `second_admin_required`; `POST /api/admin/requests` → başqa admin `…/{id}/approve` (step-up, 24 saat). Sorğu verən təsdiqləyə bilmir (403). Aktiv admin < 2 olsa 409 və `manage.py status` xəbərdarlığı.
- Təsdiqdən sonra hesab sahibinə birdəfəlik link e-poçtla gedir; parol adminə göstərilmir. E-poçt yoxdursa parol ikinci adminin ekranında bir dəfə görünür və xəbərdarlıq «yüksək» olur. Hesab sahibinə həmişə «hesabınız üçün … icra edildi» bildirişi; bütün sessiyalar bitir; tədris hissəsinə xəbərdarlıq.
- Tələbə: tək admin; açıq imtahanın siyahısındadırsa 409; saatda ≥ 10 xəbərdarlıq; hesab sahibinə bildiriş.
- Yeni və ya rolu dəyişmiş işçi hesabı (ekran idxalı daxil): xəbərdarlıq; parolu yoxdur, ilk giriş vasitəsi yalnız bu axınla.

**I-18 (P1) Parolun özünə xidmətlə bərpası.** `identity/routes.py` (`POST /api/auth/forgot`, `POST /api/auth/reset`), `identity/service.py`, `core/security.py` (`LIMITS`: 3/saat hesab + IP), giriş səhifəsi (`frontend/js/main.js` və ya giriş modulu).
- `forgot` mövcud və mövcud olmayan hesaba eyni cavabı və eyni vaxt sinfini verir. Token bazada yalnız hash, 30 dəqiqə, birdəfəlik (ikinci istifadə 400).
- İşçi yeni parolu TOTP və ya bərpa kodu ilə təsdiqləyir; TOTP-siz 403. Uğurdan sonra bütün sessiyalar bitir, sahibinə «parol dəyişdi» e-poçtu. SMTP yoxdursa `status` xəbərdar edir.

**I-19 (P1) Step-up-ın tətbiqi.** `stepup=True`: bal dərci, dərc olunmuşun dəyişməsi, təhvil, bağlama, qaytarma, təkrar imtahan vərəqi, `regrade`, düzəlişin hər addımı, əmr daxil etmə, sxem təklifi və təsdiqi, semestr bağlama, rol vermə və alma, `PUT /api/admin/settings/*`, admin sorğusunun təsdiqi, xəbərdarlığın qəbulu.
- `matrix.json`-da bu marşrutların hamısı `stepup: true`; siyahıdan kənar yeni yazan akademik marşrut testi yıxır (ad şablonu ilə yoxlama).

**I-20 (P2) Limitlər.** `core/security.py` `LIMITS`: dərc olunmuş bal dəyişikliyi 60 xana/saat/istifadəçi, qaralama 600 xana/10 dəq, davamiyyət 500 qeyd/10 dəq, step-up cəhdi 5/5 dəq.
- Aşanda 429 + `Retry-After`, heç nə yazılmır, xəbərdarlıq; `--workers 2` ilə say ortaqdır (`rate_hits`).

**I-21 (P2) Sessiya anomaliyası.** `legacy/common.py` `_session_user`, `identity/service.py`.
- İşçi sessiyasında IP şəbəkəsi (/24, IPv6 /48) və ya brauzer ailəsi dəyişəndə: `session_anomaly` auditi, istifadəçiyə bildiriş, `sessions.anomaly_at`. Sonrakı 1 saatda step-up marşrutu `stepup_at > anomaly_at` tələb edir; əməl baş verərsə xəbərdarlıq. Eyni /24 daxilində dəyişiklik siqnal vermir. Tələbə sessiyasına aid deyil.

### Dəst B4 — yoxlayıcı, xəbərdarlıqlar, audit ixracı

**I-23 (P0) Qaydalar və ekran.** `modules/integrity/domain.py` (təmiz qaydalar), `service.py`, `routes.py`, `frontend/js/integrity.js`, `shell.js` (`NAV`), `m-integrity.css`.
- Qaydalar (hər biri bir test, vaxtlılar `clock.now` yamağı ilə): `after_close` (bağlanmış cədvələ və ya bitmiş semestrə aid hər əməl, düzəliş addımları daxil), `bulk` (bir sorğuda ≥ 20 və ya saatda ≥ 50 dərc olunmuş xana), `off_hours` (23:00–06:00 Bakı), `admin_actor` (kritik), `out_of_scope`, `f_to_pass`, `import_overwrite`, `temp_password`, `mfa_reset`, `sso_link`, `staff_account`, `teacher_reassigned` (semestr başlayandan sonra fənn və ya vahid müəllimi dəyişir, N6), `rate_limited`, `session_anomaly_action`, `scheme_change`.
- `GET /api/integrity/alerts`, `POST …/{id}/ack` (qeyd məcburi), `GET /api/integrity/ledger` (əhatə ilə), `GET /api/integrity/runs`. 3 gün qəbul edilməmiş yüksək xəbərdarlıq leader-ə yüksəlir (iş).
- Zəncir, trigger və kök uyğunsuzluğu `ZEKA_SECURITY_CONTACT`, tədris hissəsi və leader-ə gedir, adminə yox.

**I-24 (P0) `integrity.check`.** `modules/integrity/check.py`, `legacy/periodic.py` (gecə 03:00, imtahan açıqdırsa gözləyir), `backend/manage.py` (`integrity-check`), `exam/service.py` (`exam-verify` jurnal xanasını da tutuşdurur).
- 7 yoxlama, hər biri üçün «təmiz baza keçir» və «müdaxilə tutulur» testi (triggerləri test daxilində silib bərpa etməklə, `test_exam_verify.py`-dəki `tamper()` nümunəsi):
  1. zəncir: hadisənin dəyişdirilməsi, silinməsi, arasına əlavə → tutulur; trigger yoxdursa tutulur;
  2. kök: son göndərilmiş köklər (`integrity_roots` və kənar fayl) zəncirin prefiksidir; yenidən yazılmış zəncir tutulur;
  3. vəziyyət ↔ təkrar oxu: `UPDATE grades` (hadisəsiz) tutulur, sətri, son yazanı və vaxtı ilə; davamiyyət və açılış saatı da;
  4. yekunlar: açıq sətir canlı hesabla, bağlı sətir dondurulmuş dəyərlə; `UPDATE final_grades` tutulur;
  5. jurnal ↔ imtahan zənciri: fərqli bal tutulur (V1-in izi);
  6. QR sənədlər: cədvəl və transkript payloadı cari dəyərlə; əvəz olunmamış fərqli sənəd tutulur;
  7. backup: son dəst yalnız oxu rejimində; onun zənciri canlının prefiksidir, bağlı cədvəl sətirləri eynidir.
- Nəticə `job_runs`-da; hər uyğunsuzluq `integrity_alerts`-də. CLI çıxış kodları 0/1/2; baza `mode=ro` ilə açılır (yazı cəhdi testi: xəta).
- Universitet dəstində müddət ölçülür (`docs/perf/integrity.md`, hədəf < 5 dəq, oxuyan sorğular bloklanmır).

**I-25 (P0) Gündəlik kök.** `integrity/service.py`, `legacy/periodic.py` (00:10), `comms` şablonu `integrity.root`.
- Hər gün `integrity_roots` sətri; e-poçt tədris hissəsinə və `ZEKA_SECURITY_CONTACT`-a (outbox sətri testi); `ZEKA_INTEGRITY_SINK` qovluğunda `roots.jsonl`-ə əlavə (fayl yalnız `a` rejimində açılır; hər sətir əvvəlkinin hash-ını daşıyır). Göndərilməyibsə audit və `ops.check` xəbərdarlığı (səssiz keçmir).

**I-26 (P1) Audit: ixrac, filtr, dəftər.** `integrity/export.py`, `legacy/periodic.py` (`audit.export`, 30 s), `legacy/r_admin.py` (`/api/admin/audit` filtr və səhifələmə), `frontend/js/staff.js` və ya admin audit modulu.
- `ZEKA_AUDIT_SINK` (zəncirli JSONL) və istəyə görə `ZEKA_AUDIT_SYSLOG=host:port`; kursor itmir, təkrar sətir yazılmır (iş iki dəfə işləyir: fayl eynidir); syslog xətası işi yıxmır, auditə düşür.
- Filtr: istifadəçi, əməl, obyekt, tarix, IP, sorğu ID; `{items,total,page,pages}`; `tests/load/test_query_plans.py`-də tam skan yoxdur.

**I-27 (P1) Bazaya giriş.** `backend/manage.py` (oxuyan əmrlər `mode=ro`: `status`, `export`, `exam-verify`, `integrity-check`, `jobs status`), `legacy/periodic.py` `ops.check` (baza, açar və kənar qovluqların icazələri), `infra/backup.sh` (açar arxivdən kənar), `docs/runbooks/integrity.md`.
- Baza faylı 0600/0640-dan geniş və ya açar baza qovluğundadırsa `ops.check` problemi bir dəfə bildirir (test: müvəqqəti qovluq).

### Dəst B5 — bağlanış

**I-28 (P0) Hücum reqressiya dəsti.** `tests/security/test_grade_integrity.py`: V1–V9, S1, N1–N10 hər biri bir hücum testi (əvvəl keçən hücum indi 4xx verir və iz qoyur); `tests/integration/test_integrity_e2e.py`: tam dövr (qaralama → dərc → dəyişiklik → təhvil → bağlama → düzəliş → təkrar imtahan → semestr bağlama → `integrity-check` təmiz).

**I-29 (P0) Qapı siyahıları.** `tests/security/matrix.json` (bütün yeni və dəyişmiş marşrutlar, `stepup`), `identity/repo.INVENTORY` + `docs/privacy/data-inventory.md` (bütün yeni şəxs sütunları; `grade_events`, `grade_statements`, `grade_corrections`, `academic_orders` = saxla), `tests/integration/test_a11y.py` + `tests/e2e/a11y.js` `SCREENS` (E3, E4, E5, E6, step-up modalı, parol bərpası: 1280 və 390 px, açıq və qaranlıq, pozuntu yox), `tests/load/test_query_plans.py` (dəftər, xəbərdarlıq, cədvəl siyahısı, audit filtri), `tools/queryplan.py`.

**I-30 (P0) Mətnlər.** `i18n/en/integrity-*.json`, `i18n/ru/integrity-*.json` (bütün yeni açarlar; `i18n/STYLE.md` və `BRIEF.md`). Yerli `extract` + `build` sonrası `stats` 100% və `lint` yeni sətir vermir. Yaradılan kataloqlar bu budaqda commit olunmur (birləşmədə qurulur).

**I-31 (P1) Demo, sənədlər, ölçmə.** Demo toxumu: bir bağlanmış cədvəl, bir gözləyən düzəliş, iki xəbərdarlıq, reyestrdə iki əmr (`docs/DEMO.md` yeni bölmə). `docs/runbooks/integrity.md` (açarın yaradılması və saxlanması, kənar qovluq və `chattr +a`, xəbərdarlığa cavab, müdaxilə məşqi, açarın dəyişdirilməsi), `docs/runbooks/release-v1.md` (pentest P0-dan sonra), təhdid modelinin yenilənməsi, `CLAUDE.md` («Things that will bite you»: tək yazma yeri, kilid triggerləri, step-up, test açarı), `docs/perf/integrity.md` (I-03, I-24 ölçmələri; oxu ssenarisi 300 müştəri 0 xəta).

**I-32 (P0) Xarici LLM söndürülüb.** Test: razılıq və konfiqsiz `identity.privacy.allowed` `False`; prod susmaya görə konfiqdə provayder yoxdur. Kod dəyişmir.

## 4. Dəstlər və asılılıq

| Dəst | İşlər | Asılıdır | Əsas fayllar |
|---|---|---|---|
| B1 təməl | I-01…I-10 | — | `core/ledger.py`, `core/reqctx.py`, `core/web.py`, `core/perms.py`, `legacy/common.py`, `legacy/store.py`, `journal/{service,repo,domain}.py`, `integration/importer.py`, `learning/service.py` (4 düzəliş), `modules/integrity/{repo,service}.py`, 0490, 0493, 0495, 0496 |
| B2 cədvəl və sxem | I-11…I-16 | B1 | `journal/{statements,corrections,schemes}.py`, `journal/routes.py`, `exam/{service,routes}.py`, `tenant/*`, `core/tenant.py`, `frontend/js/{journal,exams,records,admin-settings,admin-import}.js`, 0491, 0492 |
| B3 hesablar | I-17…I-21 | B1 | `identity/*`, `core/security.py`, giriş və admin istifadəçi ekranları, 0494 |
| B4 yoxlayıcı | I-23…I-27 | B1, B2, B3 | `modules/integrity/{domain,check,export,routes}.py`, `legacy/periodic.py`, `backend/manage.py`, `legacy/r_admin.py`, `frontend/js/integrity.js` |
| B5 bağlanış | I-28…I-32 | hamısı | `tests/security/*`, `tests/integration/*`, `i18n/en|ru/integrity-*.json`, `docs/*`, `CLAUDE.md`, toxum |

B2 və B3 B1-dən sonra paralel gedə bilər: ortaq fayl yalnız `matrix.json`-dur (B5-də yekunlaşır; hər dəst öz sətirlərini əlavə edir).

## 5. Başqa proqramlarla toxunma nöqtələri (birləşmədə baxılır)

- **classroom:** `learning/service.py`-də 4 kiçik düzəliş (I-07). Classroom yeni siyahı və növbə kodunda `journal.service.scope_students`-i çağırmalıdır. Classroom-un hər bal yazısı `journal.write_cell`-dən keçir (kilid, hadisə, bildiriş oradan gəlir). Push kanalına toxunulmur; bildirişlər `store.notify` ilə gedir.
- **syllabus:** `syllabus/service.py:209-210`-da bir çağırış dəyişir (`refresh_finals` → `rescheme`, I-15). `/verify` (`legacy/r_services.py:685`) və `store.issue_document`-də «əvəz olunub» (I-14); `docs.py`-nin su nişanına toxunulmur.
- **Miqrasiyalar:** yalnız 0490–0496; 0497–0499 ehtiyat.

## 6. Yoxlama

Hər dəstin sonunda: `ruff check . && mypy`; `for f in frontend/js/*.js; do node --check "$f"; done`; dəstin testləri; `python tests/security/test_authz_matrix.py` və fərqə baxış; `python -m pytest -q` tam (sayı artır, 0 uğursuz); commit və push (`claude/tender-meitner-avsvvh-integrity`).

Proqramın sonunda əlavə olaraq:
1. `python -m pytest tests/security/test_grade_integrity.py tests/integration/test_integrity_e2e.py -q`: V1–V9, S1, N1–N10 hamısı bağlıdır.
2. Müdaxilə məşqi əl ilə, demo bazada: `sqlite3` ilə bir bal dəyişdirilir → `manage.py integrity-check` çıxış 1, sətri göstərir; triggerlər silinib hadisə yenidən yazılır → kök uyğunsuzluğu çıxış 1.
3. Brauzer (1280 və 390 px, açıq və qaranlıq): E1–E10 axını rollarla (müəllim, seminar müəllimi, dekanlıq, tədris hissəsi, iki admin, tələbə); axe pozuntusu yox.
4. Prod rejimində test serveri: açarsız başlamır; step-up; iki adminli axın; parol bərpası (outbox).
5. `python tools/queryplan.py --dataset university` tam skan yox; `python tools/loadtest.py --scenario read --users 300 --seconds 30 --dataset faculty` 0 xəta; `docs/perf/integrity.md` rəqəmləri.
6. `python tools/i18n.py lint && stats` (yerli build ilə 100%).
7. Kod baxışı: hər tapıntını ayrıca agent təkzib etməyə çalışır; yalnız təsdiqlənən düzəldilir.

## 7. Yoxlanmayanlar və risk

- V1, V2, V4 və S1 bu yoxlamada canlı təkrarlanmayıb (imtahan axını qurulmayıb): kodun oxunması ilə təsdiqlənib. V3, V5, V6, V7 (çatma), V8, V9 canlı təkrarlanıb.
- Plan yazılıb, heç bir kod dəyişməyib. Universitet miqyasında baza hadisəsinin və gecə yoxlamasının müddəti ölçülməyib (hədəflər I-03, I-24-dədir).
- Hədd: açarı və bazanı eyni şəxs tutursa, yeganə sübut kənar kökdür. Kənar qovluğun həqiqətən dəyişməz olması serverin qurulmasından asılıdır (runbook addımı, testlə sübut olunmur).
- Hədd: iki admin və ya dekanlıq + tədris hissəsi əlbir olarsa, axın onları dayandırmır; iz və xəbərdarlıq qalır (leader və təhlükəsizlik əlaqəsinə).
- Risk: təhvil addımı və kilid triggerləri mövcud imtahan-cədvəl testlərini (`test_exam_statement.py`, `test_grade_journal.py`, idxal testləri) dəyişdirəcək; onlar yeni axına uyğun yenidən yazılmalıdır, silinməməlidir.
- Risk: iki başqa proqramla toqquşma `learning/service.py` və `syllabus/service.py:209-210`-da gözlənilir (§5).
- SSO ilə girən işçinin step-up-ı lokal TOTP tələb edir; `sso.aztu.edu.az` davranışı yoxlanmayıb.
