# Sillabus proqramı: yekun qəbul (2026-12-20)

Budaq `claude/tender-meitner-avsvvh-syllabus`, HEAD `829f43f` (baza `810d54e`). Kod dəyişdirilmədi.
Yoxlamalar: işçi qovluqda (tam dəst, lint, tiplər) və `git archive HEAD` nüsxəsində (brauzer gəzintisi, prod, sorğu planları).

## Nəticə

| # | Bənd | Nəticə |
|---|---|---|
| 1 | `git status` təmiz, HEAD push olunub | PASS |
| 2 | ruff, mypy, `node --check`, i18n, matris, sorğu planları, tam dəst | PASS |
| 3 | Brauzer gəzintisi (az/en/ru, 1440 və 390 px) | FAIL: axın tam işləyir, avtomatik yoxlamalar təmizdir, amma iki kiçik qüsur var (Q-1, Q-2) |
| 4 | Prod smoke (`ZEKA_MODE=prod`, təmiz baza, `create-admin`) | PASS |
| 5 | Hər təhlükəsizlik düzəlişinin testi var və keçir | PASS |

**Ümumi qərar: FAIL.** Bütün qapılar yaşıldır. Səbəb yalnız 3-cü bənddəki iki kiçik UX qüsurudur. Qayda belədir: «PASS yalnız heç nə səhv olmayanda».

## 1. Git

- `git status -sb`: `## claude/tender-meitner-avsvvh-syllabus...origin/claude/tender-meitner-avsvvh-syllabus`. Qabaqda commit yoxdur, dəyişiklik yoxdur.
- `git rev-parse HEAD origin/...`: hər ikisi `829f43f749c2…`.

## 2. Statik yoxlamalar və testlər

| Yoxlama | Nəticə |
|---|---|
| `ruff check .` | `All checks passed!` |
| `mypy` | `Success: no issues found in 140 source files` |
| `node --check frontend/js/*.js` | 35 fayl, 0 xəta |
| `tools/i18n.py stats` | en və ru: ui 3054/3054, server 1468/1468, content 1512/1512 (100%) |
| `tools/i18n.py lint` | 65 tapıntı. `810d54e`-də 70 idi. Yeni tapıntı yoxdur, 5-i aradan qalxıb. CI lint-i qapı kimi işlətmir. |
| `tools/i18n.py extract` + `build` (arxiv nüsxəsində) | Tərcüməsiz açar 0, problem 0. `frontend/locales` və `core/locales` dəyişmir. Yalnız `i18n/source/server.json`-da 47 sətrin yer nişanı köhnədir (məs. `service.py:739` → `:755`). Açarlar eynidir. |
| `pytest tests/security/test_authz_matrix.py` | 2 passed. Skript yenidən yazanda `matrix.json` dəyişmir (342 marşrut). |
| `tools/queryplan.py --dataset university` | Çıxış kodu 0. Oxu, qarışıq, imtahan, sillabus və cədvəl ssenarilərində tam skan yoxdur. Rəhbərliyin 13 məlum skanı `810d54e`-dəki ilə eynidir (yeni 0). Sillabus cədvəlləri: fənn 2 513, versiya 2 400, şərh 2 400. |
| Tam dəst `python -m pytest -q` | `2422 passed, 2 skipped, 4 warnings in 829.30s`, çıxış kodu 0. Atlananlar SEB vektorlarıdır (sahibin faylı). Xəbərdarlıqlar `fork()` DeprecationWarning-dir (`test_document_integrity`, `test_jobs`), proqramdan kənardır. Playwright quraşdırılıb: e2e və a11y testləri işlədi. |

## 3. Brauzer gəzintisi

### Necə aparıldı

- `git archive HEAD` → `scratchpad/syllabus/acc`. Hər dil üçün təzə `ZEKA_DATA`, `--reset`, port 5462, `ZEKA_JOBS=0`. Batch job `service.drafts_work` birbaşa çağırıldı.
- Ssenari demo fənni ELM-2105 üzərində qurulub (rauf). Hər ekran 1440×900 və 390×844 ölçüsündə açıldı. Hər dildə 76 ekran yoxlandı, 76 ekran şəkli çəkildi və bir PDF çapı alındı.
- Avtomatik yoxlamalar: JS xətası, 5xx, hər 4xx, ekrandan geniş səhifə və ya pəncərə. en və ru üçün: ekranda Azərbaycan dilində qalan sətir.
- Çərçivə əhatəsi hesabatı üçün NICE çərçivəsi `manage.py import-framework` ilə idxal edildi (demo onu idxal etmir).

### Avtomatik nəticə

| Dil | Yoxlanan ekran | JS xətası | 5xx | 4xx | Daşma | Tərcüməsiz UI sətri |
|---|---|---|---|---|---|---|
| az | 76 | 0 | 0 | 0 | 0 | — |
| en | 76 | 0 | 0 | 0 | 0 | 0 (10 sətir data idi, aşağıda) |
| ru | 76 | 0 | 0 | 0 | 0 | 0 (10 sətir data idi) |

en və ru-da qeyd olunan 5 sətir (hər biri iki ölçüdə) müəllimin yazdığı datadır, UI mətni deyil. Bunlar mühazirə materiallarının adları («Mühazirə 2. Kirxhof qanunları…») və demo testin adıdır («Məşq: Sinusoidal cərəyan», bildirişdə «New test: …»).

### Addımlar (üç dildə eyni nəticə)

| Addım | Görülən |
|---|---|
| rauf ELM-2105-i hazırlayır | Boş vəziyyət materialdan qurulacağını deyir. «Layihə hazırla» 6 nəticə və 15 həftə qurur. Məqsəd yazılır. «Versiya 1 saxlanıldı». |
| Yoxlama siyahısı | Blok yoxdur. Bir xəbərdarlıq var: «Əsas dərslik göstərilməyib». «Təsdiqə göndər» aktivdir. |
| Generatorun mətni | «Kirxhof» böyük hərflə qalır. «düsturunu», «terminlərini» kimi sözlər yoxdur. «Mühazirə N» prefiksi yoxdur. Fel xəbərdarlığı yoxdur. Həftə fəaliyyətləri müxtəlifdir. Kollokvium həftənin fəaliyyətidir, mövzu qalır. |
| N3 NICE K0714-ə bağlanır | Çərçivə əhatəsi hesabatında 3 iş rolu örtülür. |
| Şərhlər | kafedra «Həftəlik plan · 15» bölməsinə, nigar «Qiymətləndirmə» bölməsinə yazır. Toast: «Şərh yazıldı: müəllimə bildiriş göndərildi». rauf-a «Sillabusa şərh yazılıb: …» gəlir. Redaktorda açıq şərh 2 → 0. |
| Göndərmə | rauf göndərir: `1:submitted`. |
| Qaytarma | kafedra növbə pəncərəsindən qeydlə qaytarır. Banner: «Versiya 1 geri qaytarılıb · tarix · qeyd · Düzəldib…». |
| Düzəliş | rauf ədəbiyyata əsas dərslik əlavə edir. v2 göndərilir. Sonra yeni qaralama v3 saxlanır. |
| Yeni qaralamanın altında gözləyən versiya (SYL-W2) | Statuslar `3:draft, 2:submitted`. `pending_id=2`, əməliyyatlar `approve, return`. Oxu ekranında «Qərar ver» görünür. İcmalda vəziyyət «submitted»-dir. |
| Yenidən göndərmə | v3 göndərilir. v2 `withdrawn` olur. |
| Təsdiq | kafedra v3-ü protokol № 7, 2026-12-19 ilə təsdiqləyir. Protokol bazada saxlanır və oxu ekranında görünür. Pəncərədə qaytarılmış versiyadan fərq göstərilir. |
| Dərc | tedris pəncərəsində icazə qutusu ilk ekranda görünür (fəndə bal var). İcazə səbəblə verilir: «Sillabus dərc olundu». Tələbəyə bildiriş getmir, çünki ilk dərcdir (C6). Səbəb bildirişlərə düşmür (0 sətir). |
| aysel açır, çap edir | Fənn səhifəsində «Sillabus» düyməsi var. Çapda QR və kod var. Damğa «DEMO — hüquqi qüvvəsi yoxdur»-dur (demo, C16). PDF 3 səhifədir. 390 px-də daşma yoxdur. |
| QR yoxlaması (anonim) | «Sillabus qüvvədədir». Kod, fənn, semestr, versiya, dərc tarixi və SHA-256 göstərilir. Nəticə mətni, məqsəd, mövzu və şəxs adları yoxdur (sızma 0). |
| Tutor, siyasət `limited` | Müəllimdə «İzah» rejimi `disabled`-dir: «Sillabusun AI siyasəti icazə vermir». API ilə genişləndirmə 400 qaytarır. Tələbənin rejimləri `socratic, practice`-dir. |
| rauf-un düzəlişi | AI qadağan edilir, ədəbiyyat əlavə olunur. v4 göndərilir, kafedra təsdiqləyir. tedris icazəsiz dərc edir, çünki sxem dəyişməyib (SA-13). Qeyd yazılır. |
| aysel-ə bildiriş | «Fənnin sillabusu yeniləndi: …» gəlir, qeydin mətni bildirişdə yoxdur. Köhnə kod «Sillabus əvəzlənib… qüvvədə olan versiya 4» göstərir. |
| Tutor, siyasət `forbidden` | Tələbə «Bu fənn üzrə tutor bağlıdır…» görür, yazı sahəsi bağlıdır, `ask` 423 qaytarır. Müəllimin kilid qutusu işarəlidir və dəyişdirilə bilmir. |
| tedris payız semestrini batch hazırlayır | «hazırlanır: 5». Job 5 layihə yazır, mənbə `assistant`-dır. İngilis dili fənni (İNG-1105) layihə alır. 9 həftəsi yer tutucudur, çünki material 5 mövzuluqdur. Bunlar göndərişdə blokdur (C2). |
| Yaz semestri (ELM-2206 və digərləri) | Material və əvvəlki sillabus yoxdur. Layihə uydurulmur. Baş müəllimlərə «Sillabus üçün məzmun lazımdır» gedir. |
| rauf ELM-2206-nı özü hazırlayır | «Materiallarda nəticə qurmaq üçün mövzu tapılmadı: N1 nəticəsini özünüz yazın». Fokus `outcomes.0.text`-dədir. Nəticə uydurulmur. Bloklar sadalanır. |
| İcmal | tedris, nigar və rektorluq 6 fənn görür. kafedra yalnız öz kafedrasının fənnini (ELM-2105) görür. nigar və rektorluq batch başlada bilmir: 403 (C11). |
| Çərçivə əhatəsi | tedris və rektorluq üçün: fənn 12, oxuna bilən 6, nəticə 26. kafedra üçün: fənn 12, oxuna bilən 1, nəticə 6. Örtülən 3 rol hər üçündə eynidir. |
| «Cədvəlim» | rauf, kafedra, nigar və tedris üçün həftələr 1–15-dir. «Həftə 16» yoxdur. «Əlavə həftə» xəbərdarlığı yoxdur. Dərslər həftə günü ilə yazılır: 1-ci həftə Çər 16.09, Cüm 18.09, B.e. 21.09. Təsdiqsiz vaxtlar bloklamadan göstərilir (C14). |
| Yoxlama limiti | Eyni dəqiqədə 57-ci sorğu 429 alır. Limit dəqiqədə 60-dır, əvvəlki ekranlar da sayılır. |

### Qüsurlar (açıq)

- **Q-1 (kiçik, real praktika).** Batch hazırlıq məzmunu olmayan fənlər üçün də «Köməkçi 6 fənn üçün ilk layihəni hazırlayır: layihələr hazır olduqda müəllimlərə bildiriş göndəriləcək» deyir. Amma layihə yazılmır (`drafts 0`). Tədris hissəsinə heç nə demir: bildiriş yoxdur, icmalda qeyd yoxdur. Fənlər «Sillabus yoxdur» kimi qalır. «Layihələri hazırla» düyməsi yenə görünür və eyni fənləri təkrar növbəyə yazır. Yalnız baş müəllimlər «məzmun lazımdır» bildirişi alır. Yaz semestrində, üç dildə görüldü.
- **Q-2 (kosmetik).** Şərh formasında «Bənd (istəyə görə)» sahəsinin nümunə mətni («Məsələn: N2, həftə 3») 1440 px-də kəsilir. ru-da yalnız «Например:» görünür. Hər üç dildə oxu ekranında görüldü.

Düzəliş (2026-12-20, qəbuldan sonra; gəzinti təkrarlanmayıb):

- Q-1. Cavab iki say verir: layihə alacaq fənlər və məzmunu olmayan fənlər. Məzmunu dəyişməyən fənn yenidən növbəyə yazılmır, bu da cavabda deyilir. İş bitəndə batch-ı başladan şəxs nəticə bildirişi alır. İcmalda belə fənn «Məzmun gözlənilir» vəziyyətindədir (C17, 0255). Test: `test_syllabus_drafts::test_a_batch_says_what_it_will_do_tells_its_starter_the_outcome_and_repeats_nothing_unchanged`.
- Q-2. Nümunə artıq placeholder deyil: sahənin altında ipucu sətridir, `aria-describedby` ilə bağlıdır. Test: `test_syllabus_pages::test_the_note_form_s_example_is_a_whole_hint_read_with_its_field_in_every_language` (az/en/ru, 1440 və 390 px).

### Müşahidələr (qüsur sayılmadı)

- Generatorun mətni S13-ün qəbul şərtlərini ödəyir. Plan bəndi 17-nin hamısı düzəlib: düstur çərçivəsi, mövzu prefiksi, təsvirə yapışan cümlə, «Saxladıqdan sonra», «Yeni layihə», «Cədvəlim» mətni və həftə günü. Nəticə cümlələri qaydalı şablon olaraq qalır, məs. «Sinusoidal cərəyan dövrələri üzrə alınan nəticələri yoxlayır». İngilis dili fənnində də belədir: ««Describing components and functions» mövzusunu izah edir». N1/N3 və N2/N4 eyni mövzuya düşür. Müəllim redaktə edir, amma sahib bunu «qalan şablon ifadəsi» sayırsa, açıq qalır.
- Sillabus ekranlarında, bildirişlərdə və yoxlama səhifəsində fənn, kafedra və semestr adları yazıldığı kimidir (`raw_i18n`, `Lit`, `810d54e`-dən gələn qayda). Demonun öz fənn səhifəsi isə məzmun kataloqundan tərcümə edir: «Theory of electric circuits». Bu, demo məzmununa xas fərqdir. Prod-da adlar reyestrdən gəlir.
- Çap rəsmi sənəddir, etiketləri Azərbaycan dilindədir (C8). Yoxlama səhifəsində universitetin adı tenant ayarından yazıldığı kimi gəlir, sənəd yoxlamasında olduğu kimi.

## 4. Prod smoke

Təzə `ZEKA_DATA`, `ZEKA_MODE=prod`, `ZEKA_PROXY_HOPS=1`, `--public-url https://zeka.example.test`. Cookie əl ilə göndərildi, çünki prod cookie `Secure`-dur.

- `manage.py migrate`: 0251, 0252 və 0253 tətbiq olundu. `status`: pending `-`, dəyişmiş checksum yoxdur.
- `manage.py create-admin --username boss`: «created administrator boss (id 1)», müvəqqəti parol çap olundu.
- 21 yoxlama keçdi, 0 düşdü:
  - admin parolu dəyişir və ikinci addımı qoşur.
  - `/api/auth/demo` 404 qaytarır.
  - `tenant.syllabus = {hours_per_credit: 30, min_outcomes: 1, min_literature: 0}`.
  - Fakültə, kafedra, semestr, 4 şəxs, fənn və yazılış yaradılır.
  - Hər şəxs müvəqqəti parolla daxil olur, parolu dəyişir. İşçilər TOTP qoşur.
  - Materialsız layihə nəticə uydurmur. Blok yoxdur, göndərmə 200-dür.
  - Müəllif təsdiq edə bilmir: 403. Cross-site təsdiq 403-dür. Kafedra protokolla təsdiq edir: 200. Tədris dərc edir: 200.
  - Tələbə sillabusu görür. Çapda «Elektron imza ilə təsdiqlənməyib» var, «DEMO» yoxdur. QR ünvanı `https://zeka.example.test/verify/syllabus/…`-dur.
  - Yoxlama səhifəsi 200 qaytarır: DEMO, mətn və şəxs yoxdur. Naməlum kod 404-dür.
  - İcmalda vəziyyət `published`-dir. Ana səhifədə DEMO yoxdur.
- `manage.py jobs status`-da `syllabus.drafts` var. `jobs check` sillabus üçün `seal ok` deyir. Çıxış kodu 1-dir: `backup` (nüsxə qurulmayıb) və `runner` (`ZEKA_JOBS=0`). İkisi də mühit səbəbidir.

## 5. Təhlükəsizlik düzəlişləri

`security-amendments.md`-dəki SA-1–SA-18 və rəydən gələn SEC-SYL-1-in hər birinin testi var. Hədəfli dəst `444 passed in 259.63s`. Dəstə daxil olan fayllar: `test_syllabus_*.py` (13 fayl), `test_syllabus_validation`, `test_syllabus_scope`, `test_authz_matrix`, `test_layers`, `test_schema_migrations`, `test_ops_alerts`, `test_privacy`, `test_frameworks`, `test_query_plans`, `test_a11y`. Tam dəstdə də yaşıldır.

| Düzəliş | Test(lər) |
|---|---|
| SA-1 | `test_syllabus_workflow::test_the_author_does_not_approve_or_publish_their_own_syllabus`, `test_syllabus_registry` |
| SA-2 | `test_syllabus_workflow::test_a_status_changed_under_the_step_writes_nothing_it_causes`, `::test_a_step_that_lost_the_race_changes_nothing` |
| SA-3 | `tests/security/test_syllabus_scope.py`, `test_syllabus_print.py` |
| SA-4 | `test_syllabus_integrity.py`, `test_schema_migrations::test_0251_…`, `test_ops_alerts::test_a_published_syllabus_whose_seal_failed_…` |
| SA-5 | `test_syllabus_print::test_a_course_without_a_version_prints_its_draft_for_the_head_only_and_runs_no_assistant` |
| SA-6 | `test_syllabus_print::test_the_verification_shows_metadata_only_and_says_the_version_is_in_force` |
| SA-7 | `test_syllabus_print::test_a_draft_prints_no_qr_and_says_so` |
| SA-8 | `test_syllabus_workflow::test_each_step_tells_who_acts_next_and_nobody_else`, `::test_a_publication_reaches_a_thousand_students_within_the_write_lock_limit`, `test_syllabus_notes` |
| SA-9 | `test_syllabus_notes.py`, `test_syllabus_scope::test_the_queue_holds_only_the_scope_s_versions` |
| SA-10 | `test_syllabus_timetable::test_who_reads_whose_times` |
| SA-11 | `test_syllabus_drafts.py` |
| SA-12 | `test_syllabus_workflow::test_a_version_with_a_block_is_not_submitted_…`, `test_syllabus_validation` |
| SA-13 | `test_syllabus_workflow::test_an_unchanged_scheme_is_published_without_a_permission_…`, `test_syllabus_validation::test_a_publication_asks_the_score_permission_only_…` |
| SA-14 | `test_syllabus_workflow::test_the_state_lists_the_newest_fifty_versions`, `::test_the_assistant_is_rate_limited_per_user`, `tests/load/test_query_plans.py` |
| SA-15 | `test_syllabus_pages.py` (`tests/e2e/syllabus.js` işə salınır) |
| SA-16 | `test_syllabus_prod.py`, üstəgəl yuxarıdakı canlı prod smoke |
| SA-17 | `test_syllabus_notes.py`, `test_layers::test_the_syllabus_assistant_never_calls_an_external_ai`, `test_privacy.py` |
| SA-18 | `test_syllabus_workflow::test_the_published_ai_policy_binds_the_tutor` |
| SEC-SYL-1 | `test_syllabus_integrity::test_the_database_refuses_a_change_of_what_was_saved_and_decided`, `::test_the_public_check_dates_a_publication_by_its_publish_step`, `test_schema_migrations::test_0253_keeps_a_publication_s_decision` |

Gəzintidə canlı da görüldü: müəllif təsdiq edə bilmir (prod). Cross-site 403-dür. Yoxlama səhifəsi yalnız metadata göstərir. Səbəb bildirişə düşmür. Limit 429 qaytarır. nigar və rektorluq batch başlada bilmir. Tutor siyasəti məcburidir.

## Yoxlanmayan və qalan risk

- Gəzintinin skripti və ekran şəkilləri `scratchpad`-dadır, repoya yazılmayıb. Konteyner dəyişsə itəcək.
- Ekran şəkillərinin hamısı oxunmadı. Əsas ekranlar oxundu: redaktor, dərc pəncərəsi, çap 390, yoxlama, tutorun bağlı halı, icmal 390, batch, «Cədvəlim», ru pəncərəsi. Qalanlarında avtomatik yoxlamalara güvənilir.
- Batch job birbaşa çağırıldı. Job runner-in 30 saniyəlik dövrü gəzintidə işlədilmədi, onu testlər yoxlayır.
- Prod smoke loopback-də, TLS və Caddy olmadan aparıldı. SMTP yoxdur, e-poçt göndərilmədi.
- Demo bir fakültəlidir. Çoxfakültəli əhatəni yalnız testlər yoxlayır.
- Çap yalnız Chromium-un PDF-i ilə yoxlandı, kağıza çap olunmadı.
- Tam dəst başqa proqramların testləri ilə eyni vaxtda işlədi və yenə yaşıl keçdi.
