# Program «integrity» (Task 49): qərarlar və axın strukturu

Əsas: `docs/review/prod-readiness-2026-12-06.md` bölmə 2 və 4. Kod yoxlandı: `journal/service.py` (`save_grades`, `put_exam_score`, `exam_locked`), `exam_statements` (yalnız onlayn imtahan, qrup üzrə), `perms.py` (`journal.correct` = dept_head+admin), `identity/service.py` (`issue_temporary`, `reset_mfa`, TOTP `totp_last`), `store.audit`, `role_grants`, `status_events.order_no` (reyestr yoxdur).

## A. Qərarlar (hər biri bir sətir səbəblə)

1. **`cryptography` istisnası: yox.** HMAC-SHA256 stdlib-dir (`hmac`); nol-asılılıq qaydası qalır, R1 bu proqramın işi deyil.
2. **Admin texniki rol.** Qiymət, davamiyyət, imtahan balı, bağlama, istisna yazmır: universitetlərdə sistem administratoru akademik qeydə toxunmur (vəzifələrin ayrılması, ISO 27001 A.5.3). Break-glass yoxdur.
3. **Bağlanmış cədvəldən sonra düzəliş:** dekanlıq VƏ tədris hissəsi, reyestrdə mövcud əmrlə; sorğu verən təsdiq edə bilməz (dörd göz).
4. **Kağız imtahan:** cədvəli dekanlıq imtahan sessiyasının sonunda bağlayır.
5. **İdxal kilidə tabedir.** Bağlanmış sətrə yazmır, dərc olunmuş balı yalnız `--allow-overwrite --reason --by` ilə və xəbərdarlıqla əzir. Ekrandan qiymət idxalı prod-da yoxdur, yalnız CLI.
6. **Sxem:** bağlanmış semestr yenidən hesablanmır; hər semestrin sxem surəti var; hissəli dəyər 400; dəyişiklik tədris hissəsinin təsdiqi ilə, yalnız yeni semestrə.
7. **Tələbəyə bildiriş:** dərc olunmuş bal dəyişəndə həmişə (tətbiq içi + e-poçt), saatda bir kurs üzrə bir bildiriş.
8. **Parol:** e-poçt linki (SSO-ya sonra baxılacaq). Işçi üçün əlavə TOTP. Tələbə üçün yalnız link.
9. **Xarici LLM söndürülü** (`privacy.allowed` razılıq + konfiq olmadan `False`; testlə təsdiqlənir). Başqa kod yoxdur.
10. **Pentest** P0 bitəndən sonra (bu proqramın xaricində, buraxılış sənədinə yazılır).
11. **Açar:** HMAC açarı bazadan kənarda, `ZEKA_INTEGRITY_KEY_FILE` (0400, baza qovluğundan ayrı, backupa girmir). Prod-da yoxdursa yazma marşrutları başlamır; demoda `data/` içində avtomatik yaranır. Hədd: açar və baza eyni adamdadırsa kənar kök son sübutdur.
12. **Bağlama vahidi:** fənn × tədris qrupu (`teaching_unit`/qrup) × semestr. Real praktika: qrup üzrə vedomost. Mövcud `exam_statements` qalır, yeni bağlama onu da əhatə edir (onlayn imtahan bağlanması cədvəl bağlanmasının alt halıdır).
13. **Avto-bağlama yoxdur.** Semestr sonu + 14 gün bağlanmamış qrup üçün xatırlatma (dekanlığa), +30 gündə tədris hissəsinə xəbərdarlıq. Vedomostu imzalayan şəxs insandır.
14. **Dərcdən sonra, bağlamadan əvvəl dəyişiklik:** müəllim, səbəb ≥10 simvol (təkrar simvol və «yox/xxx» rədd), dərhal tələbəyə bildiriş, qaydaya düşərsə xəbərdarlıq.
15. **İmtahan xanası jurnalda əl ilə dəyişmir** (V1): onlayn imtahan balı yalnız imtahan modulunun yenidən qiymətləndirməsi ilə (imtahan zəncirinə hadisə + səbəb) dəyişir; kağız imtahan xanası adi qaydadır.
16. **Rate limit:** dərc olunmuş bal dəyişikliyi 60 xana/saat/istifadəçi, qaralama 600 xana/10 dəq, davamiyyət 500 qeyd/10 dəq; aşanda 429 və xəbərdarlıq.
17. **Xəbərdarlıq hədləri:** toplu = bir sorğuda ≥20 dərc olunmuş xana və ya saatda ≥50; iş saatından kənar = 23:00–06:00 Bakı (yalnız dərc olunmuş balın dəyişməsi); qaralama xəbərdarlıq vermir.
18. **S1:** fənnin əsas müəllimi (`courses.teacher_id` və ya mühazirə vahidi) bütün qrupları, seminar müəllimi yalnız öz vahidlərinin qrupunu görür və qiymətləndirir.
19. **V8:** davamiyyət API-si yalnız dəyişən sətirləri qəbul edir; siyahıda olmayan tələbə dəyişmir. «Hamısı iştirak etdi» ayrıca açıq bayraqdır, say qeyd olunur.
20. **V9:** `dept_head` və `office` qrantı əhatəsiz qadağandır; «universitet» əhatəsi yalnız `academic_office`, `leader` üçün.
21. **Admin əhatəsi:** prod-da ən az 2 aktiv admin; yoxdursa müvəqqəti parol/MFA sıfırlaması 409, `manage.py status` xəbərdar edir.
22. **Backup müqayisəsi:** ən son backup yalnız oxu rejimində açılır; onun zənciri canlı zəncirin prefiksi olmalı, bağlanmış cədvəl yekunları eyni olmalıdır.
23. **Audit:** IP, sessiya (id_hash-ın 8 simvolu), aktiv rol, sorğu ID-si; kənar ixrac append-only JSONL (hash-zəncirli) faylına, istəyə görə syslog; filtr ekranı (istifadəçi, əməl, obyekt, tarix, IP, səhifələmə). Saxlama ≥ 364 gün qalır.

## B. Axın strukturu

### B1. Aktyorlar və hüquqlar
| Rol | Edə bilər | Edə bilməz |
|---|---|---|
| teacher | öz vahidinin tələbələrinə bal/davamiyyət, dərc, 48 saat, dərc olunmuşu səbəblə dəyişmək (bağlanana qədər) | bağlanmışa toxunmaq, imtahan xanasını əl ilə dəyişmək |
| dept_head | öz əhatəsində oxu; düzəliş sorğusu açmaq (post-close) | təsdiqləmək, bağlamaq |
| office (fakültə əhatəsi) | qrupun cədvəlini bağlamaq; düzəlişin 1-ci təsdiqi | öz əhatəsindən kənar (404), öz sorğusunu təsdiqləmək |
| academic_office | əmr reyestrinə əmr daxil etmək, düzəlişin 2-ci təsdiqi, sxem təsdiqi, semestri bağlamaq, bütün xəbərdarlıqları görmək | öz sorğusunu və öz daxil etdiyi əmrlə öz sorğusunu təsdiqləmək |
| admin | istifadəçi/rol/ayar, audit və `integrity` hesabatlarını oxu | bal, davamiyyət, bağlama, düzəliş, sxem təsdiqi, tək başına parol/MFA |

Hər dəyişən əməl ardıcıl yoxlanır: rol → əhatə → bağlanma vəziyyəti → step-up (B6) → rate limit. Hamısı `journal.service` içindədir; marşrut yalnız çatdırır.

### B2. Bal dövrü (hər cari bal)
`draft` → (dərc, step-up) `published` → (dəyişiklik, səbəb) `published` → (dekanlıq bağlayır, step-up) `closed`. `closed` sətrə hamı üçün 403 `statement_closed`; çıxış yalnız B3. Hər keçid `grade_events` sətri (kind: draft, publish, change, import, recompute, scheme, final, correct, close, attendance, baseline) və eyni tranzaksiyada audit. Yekun (`final_grades`) hər dəyişəndə yenidən hesablanıb hadisə kimi yazılır. Dərc olunmuş bal dəyişəndə: tələbəyə bildiriş, qaydalar yoxlanır (B5).

### B3. Bağlanmış cədvəldən sonra düzəliş
`requested` (müəllim və ya dept_head, bal, yeni dəyər, səbəb, reyestrdən əmr seçir) → `office_ok` (dekanlıq, step-up) → `applied` (tədris hissəsi, step-up, avtomatik `journal.service.apply_correction`, yekun yenidən hesablanır, tələbəyə bildiriş) ; `rejected`/`cancelled`/`expired` (30 gün) yan yollar. Yoxlamalar: əmr reyestrdə var, tarixi ≤ bu gün, onu daxil edən sorğu verəndən fərqlidir; hər üç şəxs fərqlidir; hər təsdiq öz əhatəsini örtməlidir (fakültə / universitet). «Yaradılmış» yekun sənədləri (QR) dəyər dəyişəndə `superseded` işarələnir və yeni versiya çıxır; köhnə QR doğrulaması «əvəz olunub» göstərir. Hər addım xəbərdarlıq verir (after-close). Cədvəl bağlama hadisəsi zəncirdə, düzəliş əvvəlki sətri silmir, yeni hadisə əlavə edir.

### B4. Semestr və sxem
Semestri tədris hissəsi bağlayır (bütün qrup cədvəlləri bağlı olmalı). Hər semestrin sxem surəti `grading_snapshots` (hash ilə) semestr açılanda və ya ilk bal yazılanda çıxarılır. Sxem təklifi: admin və ya academic_office təklif edir; tam sxem (bütün komponentlər, çəkilər cəmi 100, hədlər monoton) deyilsə 400; təsdiq: təklif edəndən fərqli academic_office, step-up; admin təsdiq edə bilməz. Qüvvəyə minmə: yalnız hələ dərc olunmuş balı olmayan semestrlərə; açıq semestrdə dərc olunmuş bal varsa 409; bağlanmış semestr heç vaxt. Cari yekun həmişə semestrin öz surətinə görə hesablanır. Bu, V5-i yox edir.

### B5. Real-vaxt qaydalar (yazma anında, eyni tranzaksiyada)
`integrity_alerts` sətri + bildiriş (tətbiq içi və mövcud e-poçt outbox-u) bütün universitet əhatəli `academic_office` istifadəçilərinə:
bağlandıqdan/semestr bitəndən sonra dəyişiklik (yüksək); toplu; iş saatından kənar dərc dəyişikliyi; aktor admin (qeyri-mümkün olmalıdır, ona görə kritik) və ya əhatədən kənar; yekunun F-dən keçidə dönməsi; idxal ilə üzərinə yazma; müvəqqəti parol və ya MFA sıfırlaması. Eyni qayda+aktor+fənn üçün saat ərzində bir xəbərdarlıq, sayğacla. Zəncir qırılması, trigger itməsi, kök uyğunsuzluğu: `ZEKA_SECURITY_CONTACT`, academic_office və leader-ə (admin-ə yox, çünki müdaxilə edən o ola bilər). Xəbərdarlığı academic_office qəbul edir (`ack_by`, `ack_at`); 3 gün qəbulsuz yüksək xəbərdarlıq leader-ə yüksəlir.

### B6. Step-up
`POST /api/auth/step-up {code}` TOTP-ni təkrar yoxlayır (`accept_step` ilə təkrar istifadəsiz) və `sessions.stepup_at` yazır; 5 dəqiqə etibarlıdır. `@R(..., stepup=True)` olan marşrut vaxt keçibsə 403 `step_up_required` qaytarır (hadisəsiz, audit sətri ilə), frontend modal açır. Marşrutlar: dərc, dərc olunmuşun dəyişməsi, düzəlişin hər təsdiqi, cədvəl və semestr bağlama, rol vermə, ayarlar/sxem, admin təsdiqləri. Demo rejimdə atlanır; prod-da TOTP-siz işçi sessiyası zatən yoxdur. Qeyd: giriş kodu 30 san ərzində təkrar işlənmir, istifadəçi növbəti kodu gözləyir (mesajda yazılır).

### B7. Admin parolu/MFA və öz-özünə xidmət
Admin A sorğu açır (`admin_requests`: kind temp_password|mfa_reset|…) → admin B təsdiqləyir (step-up, A≠B, 24 saat) → sistem hesab sahibinə e-poçtla birdəfəlik link göndərir (parol adminə göstərilmir); e-poçt yoxdursa B-nin ekranında bir dəfə göstərilir və xəbərdarlıq «yüksək» olur. Hər iki halda hesab sahibinə «sizin hesabınız üçün … tələb olundu/icra edildi» e-poçtu, işçi hesabı üçün academic_office-ə xəbərdarlıq, bütün sessiyalar ləğv. Öz-özünə: `/api/auth/forgot` həmişə eyni cavab verir; token hash olaraq saxlanır, 30 dəq, birdəfəlik, 3/saat hesab+IP; işçi yeni parolu TOTP/bərpa kodu ilə təsdiqləyir; MFA itirilibsə yalnız admin axını.

### B8. Yoxlayıcı və kök
`integrity.check` gecə 03:00 (`periodic.py`) və `manage.py integrity-check [--json] [--root HEX]` (oxuma rejimi `mode=ro`; çıxış 0 təmiz, 1 uyğunsuzluq, 2 baza/açar yox): 1 zəncir+triggerlər, 2 kök, 3 cari vəziyyət ↔ hadisələrin təkrarı, 4 yekunların yenidən hesabı, 5 jurnal ↔ imtahan zənciri, 6 QR sənədləri, 7 backup. Nəticə `job_runs`; hər uyğunsuzluq sətri istifadəçi/vaxt ilə `integrity_alerts`. Gündəlik kök (`integrity_roots`: gün, son seq, mac) 00:10-da e-poçtla və `ZEKA_INTEGRITY_SINK` qovluğuna append-only fayl kimi yazılır. İlkin baza: ilk başlanğıcda `ensure_baseline` mövcud `grades/grade_changes/final_grades/attendance` üçün `baseline` hadisələri yazır (açar migrasiyada ola bilmədiyi üçün SQL-də deyil).

### B9. Əhatə, sessiya siqnalı
Sessiya anomaliyası: işçi sessiyasında IP şəbəkəsi (/24, IPv6 /48) və ya brauzer ailəsi dəyişsə `session_anomaly` auditi və istifadəçiyə bildiriş; sonrakı 1 saat ərzində dərc/düzəliş/bağlama əməli yeni step-up tələb edir və academic_office-ə xəbərdarlıq gedir. Rol qrantı: scope_type məcburidir, qrant step-up ilə, yazma imkanlı rol qrantı academic_office-ə xəbər verir; mövcud əhatəsiz qrantlar migrasiyada hesabata düşür, əhatə vermir.

## C. Koda uyğunluq və miqrasiyalar
0490 `grade_events` (+append-only triggerlər, `integrity_roots`); 0491 `grade_statements`, `academic_orders`, `grade_corrections`; 0492 `grading_snapshots`; 0493 audit konteksti (ALTER) + `integrity_alerts`; 0494 `admin_requests`, `password_resets`; 0495 `sessions.stepup_at`, qrant əhatə yoxlaması; 0496–0499 ehtiyat. Yazma yeri tək: `journal.service._event(...)`; `store.audit` kontekst dəyişənini `before()`-dan götürür. `perms.py`: admin `journal.correct`-dən çıxarılır, `journal.close`/`journal.approve`/`orders.manage` əlavə olunur. Marşrut dəyişikliyi `matrix.json` yenilənməsi ilə. S1-in `learning.service.teacher_scope` funksiyasını classroom proqramı çağırır; push kanalına toxunulmur. Yeni mətnlər `i18n/en|ru/integrity-*.json`.
