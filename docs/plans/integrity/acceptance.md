# Program «integrity» (Task 49): yekun qəbul

Tarix: 2026-12-20. Budaq: `claude/tender-meitner-avsvvh-integrity`. Yoxlanan commit: `195eacb` (baza `810d54e`).
Kod dəyişdirilmədi. Bu sənəd yeganə əlavədir.

**Nəticə: FAIL.** 5 bənddən 4-ü yaşıldır. Brauzer gəzintisində bir qüsur tapıldı: 390 px-də ingilis və rus dilində
jurnal səhifəsi üfüqi sürüşür (bənd 3, Q-1). Qalan hər şey yaşıldır.

| # | Bənd | Nəticə |
|---|---|---|
| 1 | git təmizdir, HEAD push olunub | PASS |
| 2 | ruff, mypy, node, i18n, matris, sorğu planı, tam suite | PASS |
| 3 | Brauzer gəzintisi (demo 5422 + prod), 1440/390, az/en/ru | **FAIL** (Q-1) |
| 4 | Prod smoke: `ZEKA_MODE=prod`, təmiz data, `create-admin` | PASS |
| 5 | Hər təhlükəsizlik düzəlişinin (SA-01..SA-37) testi var və keçir | PASS (SA-37: birləşmə hissəsi qalır) |

## 1. git

- `git status -sb`: `## claude/tender-meitner-avsvvh-integrity...origin/claude/tender-meitner-avsvvh-integrity`. Dəyişiklik
  yoxdur, «ahead» yoxdur.
- `git rev-parse HEAD origin/claude/tender-meitner-avsvvh-integrity`: hər ikisi `195eacb5465297928a35b405bb9d2c8184e40405`.
  Bu, `git fetch`-dən sonra yoxlanıb.

## 2. Yoxlamalar (hər birinin nəticə sətri)

| Yoxlama | Nəticə sətri |
|---|---|
| `ruff check .` | `All checks passed!` |
| `mypy` | `Success: no issues found in 154 source files` |
| `node --check frontend/js/*.js` | 38 fayl, xəta yoxdur |
| `tools/i18n.py stats` | en/ru: `ui 3201/3201`, `server 1559/1559`, `content 1520/1520` (100%) |
| `tools/i18n.py lint` | `LINT: 69 finding(s) in 181 file(s)`. Bazada (`810d54e`) 70 idi: yeni tapıntı yoxdur, biri azalıb (`əmr № {order}`) |
| `tests/security/test_authz_matrix.py` | `3 passed in 0.11s`, `matrix.json` dəyişmədi |
| `tools/queryplan.py --dataset university` | çıxış 0; 13 989 sorğu, 12 ssenari. Tam skan yalnız `leader` ssenarisindədir: skript onu bildirir, amma səhv saymır (`tools/queryplan.py:17`). Bütövlük cədvəlləri: `grade_events` 3364, `integrity_alerts` 2002, `audit` 3048, `grade_statements` 1501 |
| `python -m pytest -q` | `2612 passed, 5 skipped, 4 warnings in 1051.72s (0:17:31)`, çıxış 0 |

Atlanan 5 test:
- 3-ü `test_grade_integrity.py:815`-dəki parametrli hallardır: administrator akademik qeydi oxuyur. Bu, I-04 qərarıdır.
- 2-si SEB testləridir (`test_seb_config_key.py:84, 93`). Onlara xarici fayllar lazımdır və bu, əvvəldən belədir.

a11y və e2e brauzer testləri suite-in içində işlədi, çünki `tests/e2e` asılılıqları quraşdırılıb.

## 3. Brauzer gəzintisi

**Mühit:**
- `git archive HEAD` → `…/scratchpad/integrity/acc`.
- Demo: yeni data qovluğu, port **5422**, `--public-url http://127.0.0.1:5422`, SMTP sink (127.0.0.1:2526).
  `ZEKA_INTEGRITY_SINK` və `ZEKA_AUDIT_SINK` data qovluğundan kənardadır.
- Prod üçün ikinci server port 5423-dədir (bənd 4). İki admin, ikinci addımın sıfırlanması və e-poçt linki yalnız prod-da var:
  `needs_second_admin` = `config.prod()`.
- Playwright (Chromium). Skriptlər: `…/scratchpad/integrity/accpw/*.js`.

**Ön şərt** (tətbiqin öz API-si ilə, inteqrasiyaya aid deyil):
- Müəllim ELM-2105 üçün 4 imtahan sualı yaradıb təsdiqlədi.
- Bu gün üçün onlayn imtahan açdı.
- İT-25-2-nin 6 tələbəsi imtahanı verdi.

### Demo (5422)

| Addım | Nəticə | Sübut |
|---|---|---|
| W1.1–W1.3 Müəllim (az, 1440) KM-25-1 üçün Kollokvium 1 qaralamalarını saxlayır və dərc edir. Kağız imtahanın ballarını jurnala yazır, dərc edir | PASS | API: 35 xana `draft`, sonra `published`. Düymə «Dərc et (35 qaralama)» |
| W1.4 Dərc olunmuş balın dəyişməsi | PASS | Səbəb pəncərəsi açılır. Bal 8-dən 9-a dəyişir. Hadisə: `change`, `reason` «Yoxlamada hesablama səhvi tapıldı», `actor_role=teacher` |
| W1.5 KM-25-1 cədvəli (kağız imtahan) təhvil verilir | PASS | status `submitted` |
| W1.6–W1.7 Onlayn imtahan: bağla, nəticəni aç, səbəblə yenidən qiymətləndir (imtahan səhifəsində) | PASS | `exam.closed`, `exam.released`, `score.changed`. Dəftərdə hadisə `regrade` (0.00-dan 2.00-a) |
| W1.8 İT-25-2 (onlayn) təhvil verilir, iştirak etməyənlər «gəlmədi» kimi qeyd olunur | PASS | 32 = 38 − 6, status `submitted` |
| W2.1 Dekanlıq kağız imtahanın cədvəlini «Qiymət cədvəlləri»ndə bağlayır | PASS | «Cədvəl bağlandı», status `closed` |
| W2.2 Dekanlıq onlayn imtahanın cədvəlini «İmtahanlar → qruplar»da bağlayır | PASS | İT-25-2 `closed` |
| W2.3–W2.4 İki bağlı cədvəlin QR sənədi var və açılır | PASS | sənəd 17 və 18, səhifədə SVG QR |
| W3.1 Müəllim bağlı xananı dəyişməyə çalışır | PASS | UI-da input yoxdur. `PUT …/grades` → 403 `statement_closed`, bal 20 qalır |
| W3.2 Bağlandıqdan sonra onlayn nəticəni yenidən qiymətləndirmək | PASS | 409 «Cədvəl təhvil verilib və ya bağlanıb…» |
| W4.1 Tədris hissəsi 305/A əmrini skanı ilə reyestrə daxil edir (UI) | PASS | «Əmr reyestrə daxil edildi», əmr 3, fayl 22 |
| W4.2 Müəllim bağlı xana üçün düzəliş sorğusu açır: əmr 305/A, İmtahan 20-dən 30-a | PASS | sorğu 2, `requested` |
| W4.3 Tədris hissəsi dekanlıqdan əvvəl təsdiq edə bilmir | PASS | 409 «Düzəliş əvvəlcə dekanlıqda təsdiqlənməlidir» |
| W4.4 Dekanlıq təsdiq edir | PASS | `office_ok` |
| W4.5 Tədris hissəsi tətbiq edir | PASS | «Düzəliş tətbiq olundu», bağlı xana 20-dən 30-a |
| W5.1 Tələbə (s058) dəyişmiş nəticəni görür: az 1440, en 390, ru 1440 | PASS | «Elektrik dövrələrinin nəzəriyyəsi 6 62,1 D» (32,1 + 30). en: «… 62.1 D» |
| W5.2 Tələbəyə bildiriş gedir (az/en/ru). Mətndə bal, səbəb və aktor yoxdur (SA-28) | PASS | «ELM-2105 fənnində balınıza düzəliş tətbiq olundu / Sistemə daxil olub baxın.», zəngin siyahısındadır |
| W6.1 Administrator jurnalı açır | PASS | input, «Saxla» və «Dərc et» yoxdur |
| W6.2 Administrator bal, dərc, davamiyyət, cədvəl bağlama və təhvil yazmağa çalışır | PASS | 5 sorğunun hamısı 403, xana dəyişmir |
| W6.3 Rədd edilmiş hər yazının audit sətri var | PASS | `refused`: kim, rol, IP, sessiya, `request_id` |
| W7.1 F-dən keçid balına düzəliş (demonun ELM-2190 sorğusu) | PASS | xəbərdarlıq `f_to_pass` |
| W7.2 Tədris hissəsi «Bütövlük» səhifəsində xəbərdarlıqları görür | PASS | 6 sətir: `after_close` və `f_to_pass` |
| W7.3 Xəbərdarlığı qeydlə qəbul edir | PASS | «Xəbərdarlıq qəbul edildi» |
| W7.4 Öz əməlinin xəbərdarlığını qəbul edə bilmir | PASS | 403 «Öz əməlinizin xəbərdarlığını siz qəbul edə bilməzsiniz…» |
| W7.5–W7.6 «Gecə yoxlaması», «Köklər» və «Qiymət dəftəri» tabları | PASS | Yoxlama `clean`, `head 3364`. Dəftərin ilk səhifəsi 50 sətir |
| W8.1 `manage.py integrity-check` canlı bazada | PASS | `grade ledger: head 3569 · CLEAN`, çıxış 0 (7 yoxlama: 6-sı `ok`, `backup` `skipped`) |
| W8.2 Nüsxədə bağlı xanaya birbaşa `UPDATE` | PASS | trigger rədd edir: `statement_closed` |
| W8.3 Nüsxədə triggerlər silinir, bal 30-dan 50-yə dəyişir, triggerlər eyni mətnlə qaytarılır | PASS | `state findings 1 · problem=differs … user_id=70 … event_seq=3563`, çıxış 1 |
| W8.4 Üstəlik dəftərin hadisəsi də dəyişdirilir | PASS | `chain findings 1 · problem=mac seq=3563`, çıxış 1 |
| W9 Bütövlük ekranları: 7 rol × 24 səhifə × az/en/ru × 1440/390 (42 dəst). Konsol xətası, ≥400 cavab, səhifə sürüşməsi, xəta bloku axtarıldı | **38 PASS, 4 FAIL** | 4 FAIL-ın hamısı Q-1-dir |

### Prod (5423, bənd 4-ün bazası)

| Addım | Nəticə | Sübut |
|---|---|---|
| P1.1 `create-admin` ilə yaranan iki admin ilk girişdə müvəqqəti parolu dəyişir və TOTP qoşur | PASS | 10 bərpa kodu, `must_change` sönür |
| P1.3 Bir admin işçiyə müvəqqəti parol verir | PASS | 409 `second_admin_required`, sonra sorğu 1 |
| P1.4 Sorğunu açan admin onu özü təsdiq edə bilmir | PASS | 403 `own` |
| P1.5 İkinci admin kodla təsdiq edir | PASS | Parol bir dəfə göstərilir, çünki ünvan hələ təsdiqlənməyib (SA-03) |
| P1.6 Müəllim daxil olur, parol seçir, TOTP qoşur | PASS | |
| P2.1 Bu gün qoyulmuş ünvana bərpa linki getmir (SA-01) | PASS | 45 saniyə: e-poçt yoxdur, cavab eynidir |
| P2.2 Bərpa linki e-poçtla gəlir (en, 390) | PASS | Mövzu «Zəka: parolun bərpası». Link `http://127.0.0.1:5423/#/reset/<token>`: `--public-url`-dan qurulur, token fraqmentdədir |
| P2.3 Səhv TOTP kodu | PASS | rədd edilir («Wrong code. 4 attempts left»), link qalır |
| P2.4 Doğru kodla yeni parol | PASS | Yeni parol və TOTP ilə giriş işləyir. Avtomatik giriş yoxdur |
| P2.5 Link ikinci dəfə | PASS | «Link etibarsızdır…» |
| P3.1 Bir admin (ru) müəllimin ikinci addımını sıfırlamağa çalışır | PASS | sıfırlanmır, sorğu 2 (`mfa_reset`) açılır |
| P3.2 İkinci admin (en, 390) kodla təsdiq edir | PASS | `act-code` pəncərəsi, `approved` |
| P3.3 Hesab sahibinə e-poçt gedir | PASS | `rauf@aztu.test`: «…sorğusu açıldı: İkinci addımın sıfırlanması» və «…icra edildi: İkinci addımın sıfırlanması». Təhlükəsizlik əlaqəsinə də: «Hesabın ikinci addımı sıfırlandı» |
| P3.4 Müəllim növbəti girişdə | PASS | birbaşa yeni TOTP qoşmağa yönəlir (`scope mfa_enroll`) |
| P4.1 Admin real fəndə (EM-101, yazılmış tələbə) yazmağa çalışır | PASS | bal, dərc və təhvil yazıları step-up kodundan əvvəl də, sonra da 403-dür |

**Simulyasiya** (yalnız prod nüsxəsində bir SQL yazısı): P2.2–P2.5 üçün müəllimin `email_changed_at`-ı 8 gün geri çəkildi.
Səbəb: SA-01 və SA-03 yeni ünvana linki 1 gün (öz-özünə bərpa) və 7 gün (admin linki) saxlayır. Saat dəyişəni yoxdur.
P2.1 bu saxlamanın özünü simulyasiyadan əvvəl canlı göstərir.

Skriptdəki səhvlər (yanlış login, sahə adı, qayda adı və s.) düzəldildi və addımlar yenidən işlədildi.
`results.jsonl`-dakı köhnə FAIL sətirləri bu səhvlərdəndir, məhsula aid deyil. Cədvəllərdə son nəticə verilib.

### Q-1 (qüsur): 390 px-də en/ru jurnalda üfüqi sürüşmə

- **Harada:** `/journal?view=grades`, en və ru, eni 390 px.
- **Kimdə:** bütün fənləri görən rollar: dekanlıq, tədris hissəsi, rəhbərlik, administrator, kafedra müdiri.
- **Nə olur:** `document.scrollingElement.scrollWidth` 393, eni isə 390. Fənn seçimi (`#j-course`) kartın və ekranın sağ kənarından çıxır.
- **Kimdə yoxdur:** az dilində (sağ kənar 387 px) və müəllimdə (ən uzun ad qısadır).
- **Səbəb:**
  - `frontend/js/journal.js:34` `style="max-width:360px"` saxlayır. Ekranın eni nəzərə alınmır, `max-width:100%` yoxdur.
  - Seçimin eni ən uzun fənn adı ilə böyüyür. Ən uzun ad bu proqramın yay məktəbi kursudur:
    «ELM-2190 · Electrical Measurements (intensive course)», ru: «ELM-2190 · Электрические измерения (интенсивный курс)».
  - Bu ad demoya Integrity B5 (I-31) ilə əlavə edilib.
  - 360 px həddi bazada da var, amma qüsur bu proqramın məlumatı ilə görünür.
- **Sübut:**
  - W9-un 4 FAIL sətri: admin və dept_head, en və ru, 390.
  - Ayrı yoxlama: office/en, academic_office/ru, leader/en, office/ru, hamısında 393 > 390.
  - Şəkil: `…/acc-shots/dbg-admin-en-390.png`.
- **Təsir:** WCAG 1.4.10 (Reflow) pozulur. Telefonda səhifə 3 px yana sürüşür. a11y testi (axe) bunu tutmur.
- **Düzəliş:** kod dəyişdirilmədi. Ehtimal olunan düzəliş seçimə `max-width:min(360px,100%)` vermək və 390 px-də sürüşmə
  yoxlamasını testə əlavə etməkdir.

### Qüsur sayılmayan, amma konsolda görünənlər

- **400 (səbəb soruşur).** Dərc olunmuş balın ilk saxlanışında `PUT …/grades` 400 qaytarır. Server səbəb istəyir, UI səbəb
  pəncərəsini açır (`journal.js:121`). Bu, layihənin seçdiyi əl sıxışmasıdır.
- **409 (ikinci admin).** `second_admin_required` da eyni üsuldur (`core.js` `secondAdmin`).
- **403 `/api/radar`.** Prod-da fənni olmayan müəllimin ana səhifəsində `GET /api/radar` 403 verir və konsolda görünür. UI bunu
  səssiz tutur. Bu, bazada (`810d54e`) da var və Zəka Radar-a aiddir, bu proqrama yox.

## 4. Prod smoke (port 5423, təmiz data qovluğu)

| Yoxlama | Nəticə |
|---|---|
| Açar `ZEKA_DATA`-dan kənardadır (0400). İki kənar qovluq 0700-dür | hazırlandı |
| `manage.py status` (boş baza) | 79 gözləyən miqrasiya göstərilir, çıxış 0 |
| `manage.py migrate` | 0001…0499 tətbiq olundu, çıxış 0 |
| `create-admin --username admin`, `create-admin --username admin2` | çıxış 0. Müvəqqəti parol bir dəfə göstərilir |
| `/healthz` | `{"ok": true, …}` |
| `POST /api/auth/demo` | 404: prod-da demo girişi yoxdur |
| Başlıqlar | CSP, `X-Frame-Options`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`, `CORP` var. HSTS yoxdur, çünki http |
| `/api/bootstrap` | `mode prod`, `user None` |
| İnsan seed edilmir | yalnız yaradılanlar: 2 admin, 1 müəllim, 1 tələbə |
| `manage.py status` (sonra) | `unscoped grants: 0`, `admin with academic role: 0`, `active admins: 2`, `e-mail: on` |
| `manage.py integrity-check` | `head 1 · CLEAN`, çıxış 0 |
| Gündəlik kök | təhlükəsizlik əlaqəsinə e-poçtla getdi |
| Server loqu | `traceback` və `error` yoxdur |

Gözlənilən mühit xəbərdarlıqları:
- `grade ledger: WARNING: db_mode`: nüsxənin bazası 0644-dür. Runbook 0600 tələb edir.
- `alert recipients … 0`: təzə bazada hələ tədris hissəsi yoxdur.
- `/.well-known/security.txt` 404: `ZEKA_SECURITY_EXPIRES` qoyulmayıb. Bu, Task 41-in qaydasıdır.

## 5. Təhlükəsizlik düzəlişləri (`security-amendments.md`)

Hər SA-nın testi var. Hamısı tam suite-də keçdi (2612 passed, 0 failed).

| SA | Test(lər) |
|---|---|
| 01 | `test_admin_requests.py::test_a_staff_account_s_role_address_and_department_change_by_two_administrators`, `…::test_a_new_staff_account_and_a_screen_import_of_one`, `test_password_reset.py::test_an_address_set_today_gets_no_link` |
| 02 | `test_admin_requests.py::test_every_staff_role_grant_and_a_reactivation_take_two_administrators`, `test_grade_integrity.py` (trigger) |
| 03 | `test_admin_requests.py::test_an_address_set_this_week_gets_no_link_and_the_approver_sees_who_set_it`, `…::test_the_account_the_request_is_about_never_approves_it` |
| 04 | `test_grade_integrity.py`, «SA-04: a department head corrects attendance, never a score» bölməsi |
| 05 | `test_grade_integrity.py::test_v7_scores_and_opening_balances_are_never_imported_from_the_screen` |
| 06, 08, 11 | `test_grade_ledger.py` (genesis, hər sütun MAC-dadır, IP zəncirdə yoxdur), `test_modes.py::test_prod_never_starts_without_a_usable_grade_ledger_key` |
| 07 | `test_integrity_check.py::test_the_tail_cut_between_two_daily_roots_is_caught_by_the_audit_export_s_head` |
| 09, 10 | `test_integrity_check.py::test_a_closed_statement_set_back_to_open_with_its_locks_removed_is_found`, `test_statements.py::test_the_record_s_tables_refuse_a_direct_rewrite` |
| 12, 13, 34 | `test_integrity_ops.py` (bərpa, `status`), `test_integrity_export.py::test_the_root_e_mail_says_every_day_what_is_not_kept_outside` |
| 14, 15, 16 | `test_statements.py` (SA-14, SA-15, SA-16 bölmələri), `test_grade_integrity.py::test_sa15_…` |
| 17 | `test_statements.py::test_the_registry_takes_an_order_with_its_own_scanned_file_once`, `…::test_an_order_s_file_is_read_by_its_parties_only_…`, `…::test_an_order_behind_more_than_five_corrections_is_an_alert` |
| 18 | `test_grade_integrity.py::test_sa18_another_faculty_course_group_a_student_or_the_administrator_reach_nothing` (parametrli) və yanındakı testlər |
| 19 | `test_statements.py::test_a_correction_needs_the_dean_s_office_and_then_the_academic_office_with_a_registered_order` («əvəz olunub», yeni kod yoxdur) |
| 20, 21, 22 | `test_mfa.py`, step-up bölməsi (I-09), `test_oidc.py` |
| 23, 24, 33 | `test_stepup_limits.py`, `test_authz_matrix.py` (`stepup` sütunu), `test_admin_requests.py` (kod gövdədədir) |
| 25 | `test_password_reset.py` |
| 26 | `test_request_context.py` |
| 27, 28, 29 | `test_integrity_alerts.py`, `test_request_context.py`, `test_admin_requests.py` |
| 30 | `test_integrity_export.py` |
| 31, 36 | `test_privacy.py` |
| 32 | `tests/load/test_query_plans.py`, `test_grade_integrity.py`. Bundan əlavə `tools/queryplan.py` (bənd 2) |
| 35 | `test_integrity_check.py::test_the_latest_backup_is_a_prefix_of_the_live_chain_and_holds_the_same_closed_rows` |
| 37 | Bu budaqdakı hissə keçir: `test_layers.py`, `test_grade_integrity.py`, o cümlədən tapşırıq və təhvil marşrutları ilə S1 əhatəsi. Sənəd testi «birləşmiş budaqda» istəyir: classroom və syllabus ilə birləşmədə yenidən işlədilməlidir |

Gəzinti bunları canlı da göstərdi:
- SA-01/03: P2.1, P1.5.
- SA-24: kod pəncərəsi.
- SA-27: W7.4.
- SA-28: W5.2.
- I-04: W6.
- SA-06/07/08/09: W8.

## Yoxlanmayanlar və qalan risk

- **Q-1 açıqdır:** bənd 3 FAIL-dır, buna görə proqram qəbul olunmur.
- **SA-37:** classroom və syllabus ilə birləşmiş budaqda testlər hələ işlədilməyib.
- **Real SMTP və TLS:** e-poçt yerli sink ilə yoxlanıb. Real relay, TLS və HSTS (https arxasında) yoxlanmayıb.
- **Saatdan asılı hallar:** ünvanın «yetişməsi» SQL ilə simulyasiya edilib. Gecə 03:00 yoxlaması və 00:10 kökü real vaxtda
  gözlənilmədi: start zamanı işləyənlər və testlər göstərilib.
- **Brauzer:** yalnız Chromium. Safari və Firefox, real telefon, ekran oxuyucu yoxlanmayıb.
- **Prod-da kağız imtahan:** prod-da yalnız admin tərəfi yoxlandı. Prod rejimində tam bal dövrü, o cümlədən step-up ilə
  dekanlığın bağlaması, testdədir (`test_integrity_e2e.py`, `test_statements.py`), gəzintidə yox.
