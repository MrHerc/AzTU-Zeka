# Fərdi məlumatların qorunmasına təsirin qiymətləndirilməsi (DPIA): Zəka platforması

**Vəziyyət: layihə. İmzalanmayıb, hüquqşünas baxmayıb.** Tərtib tarixi: 2026-12-23. Kodun vəziyyəti: `661e51e` və 5.1, 5.6-cı bəndlərdəki düzəlişlər.

Oxucu: universitetin rəhbərliyi və hüquqşünası. Sənədin məqsədi qərar üçün əsas verməkdir: emal başlaya bilərmi, hansı
şərtlərlə və nə bağlandıqdan sonra.

Tətbiq olunan hüquq Azərbaycan Respublikasının «Fərdi məlumatlar haqqında» Qanunudur (998-IIIQ). GDPR burada yalnız
metod kimi işlənir: sənədin quruluşu 35(7)-ci maddəyə, WP248 təlimatına və ICO şablonuna uyğundur. GDPR-in heç bir
müddəası bu sənəddə öhdəlik kimi verilmir.

Sənəddəki hər tədbirin yanında sübut göstərilir: fayl və ya testin adı. Sübutu olmayan iddia «yoxlanmayıb» kimi
işarələnir. Boş yerlər «______ (universitet)» şəklində yazılır və 10-cu bölmədə bir siyahıda toplanır.

## Xülasə

| Sual | Cavab |
|---|---|
| Emal yüksək risklidirmi? | Bəli: tələbələrin profilləşdirilməsi (Zəka Radar), imtahan jurnalı, sağlamlıq sənədləri, yazışma, AI |
| Ən yüksək qalıq risklər | D-07 (tibbi arayışlar), D-13 (tək server, kənar sınaq və insident hazırlığı yoxdur), D-16 (qeydiyyat, razılıq forması və bildiriş təsdiqlənməyib) |
| Real tələbə məlumatından əvvəl mütləq lazım olanlar | 7-ci bölmədəki «əvvəl» şərtləri |
| Tövsiyə | Şərtlər yerinə yetirildikdən sonra bir fakültə ilə pilot. Xarici AI söndürülmüş qalır |

## 1. Ehtiyac və əhatə

**Niyə lazımdır.** Platforma universitetin mövcud sistemlərini əvəz edir (`SPEC.md`, «Objective»). O, tələbələrin
akademik qeydini aparır, onları sistemli şəkildə qiymətləndirir və profilləşdirir, yazışmanı saxlayır və sağlamlıq
sənədləri qəbul edir. Subyektlərlə universitet arasında güc fərqi var. `docs/security/nist-csf-profile.md` (9-cu bənd)
bu qiymətləndirməni sahibin işi kimi göstərir.

**Əhatəyə daxildir:** platformanın bütün modulları (`SPEC.md`, «Capability Map»), köhnə sistemlərdən köçürmə, ehtiyat
nüsxələr. **Əhatədən kənardır:**

- Qəbul, məzun və kadr sistemləri: platformada yoxdur (`docs/privacy/data-inventory.md`, «Qərarlar», 6).
- Universitetin öz imtahan zallarındakı video müşahidə. Universitetin qaydası imtahanların video ilə qeyd olunduğunu
  deyir (`docs/research/01-azerbaycan-bazar-ve-qanun.md`, §3). Zəka platforması video çəkmir və saxlamır. Həmin emal
  üçün ayrıca qiymətləndirmə lazımdır.
- «Tələbə-məzun» reyestri və TMİS: birbaşa inteqrasiya yoxdur, yalnız fayl ixracı (`SPEC.md`, «Out of Scope»).

**Rollar.** İnventar universiteti operator kimi göstərir (`data-inventory.md`, «Maddə 15 qeydiyyatı üçün xülasə»).
Qanundakı «mülkiyyətçi» və «operator» rollarının universitetlə proqramın təchizatçısı arasında bölgüsünü hüquqşünas
təsdiqləyir. Məlumatların emalı haqqında müqavilə hələ yoxdur (`nist-csf-profile.md`, 2-ci nəzarət).

## 2. Emalın təsviri

### 2.1. Xarakter

Platforma veb portaldır. Məlumat bir SQLite bazasında və yüklənmiş fayllar qovluğunda saxlanır (`CLAUDE.md`,
«Storage»). İlk yerləşdirmə tək serverdə, ölkə daxilində nəzərdə tutulub (`SPEC.md`, «Assumptions», 4). Hədəf server
hələ təyin olunmayıb (`docs/runbooks/release-v1.md`, №1). Hər universitetin ayrıca yerləşdirməsi var
(`nist-csf-profile.md`, 21-ci nəzarət). Məlumatın mənbələri: köhnə sistemlərdən idxal, işçilərin qeydləri, şəxsin özünün
yazdıqları və yüklədikləri, platformanın hesabladığı nəticələr (Radar balı, xəbərdarlıq, oxşarlıq işarəsi).

### 2.2. Əhatə

| Göstərici | Dəyər |
|---|---|
| Subyektlər | Tələbələr, müəllimlər, işçilər (`data-inventory.md`, «Qərarlar», 6) |
| Tələbələrin sayı | ______ (universitet) |
| Müəllim və işçilərin sayı | ______ (universitet) |
| Yetkinlik yaşına çatmamış tələbə varmı | ______ (universitet) |
| Məlumat kateqoriyaları | Kimlik və təhsil məlumatı, akademik qeyd, müraciət və sənədlər, yazışma və AI söhbətləri, texniki jurnallar |
| Həssas məlumat | Qayıbın üzrlü hesab edilməsi üçün yüklənən tibbi arayış; tələbə biletinin bərpası üçün 3×4 fotoşəkil (`backend/migrations/0461_request_types.sql`); sərbəst mətnlərdə şəxsin özünün yazdıqları |
| Saxlama | `data-inventory.md`, «Saxlama müddətləri»; akademik qeydin müddəti təyin olunmayıb («Q-müddət») |
| Coğrafiya | Ölkə daxilində server. Ölkədən kənara çıxa bilən axınlar: brauzerlərin push xidmətləri; açılarsa xarici AI xidməti; universitet bulud xidməti seçərsə, SSO kimlik provayderi və SMTP serveri; administratorun qoşduğu vebhuk ünvanı (kod ölkəni yoxlamır) |

### 2.3. Kontekst

Tələbə universitetdən asılıdır: razılıq yalnız imtinanın zərəri olmayan yerdə əsas götürülür (`data-inventory.md`,
«AI köməkçiləri: hüquqi əsas»). Risk balı, oxşarlıq işarəsi və AI tələbələrin gözləmədiyi emaldır. Platforma real tələbə
məlumatı ilə hələ işləməyib: demo məlumatı sintetikdir (`CLAUDE.md`), Radar modelinin düzgünlüyü real məlumatda ölçülməyib.

### 2.4. Məqsədlər və hüquqi əsas

Kodlar inventarın «Hüquqi əsas kodları» cədvəlindəndir. Hər sütun üzrə əsas `data-inventory.md`-nin cədvəlindədir.

| Məqsəd | Əsas | Qeyd |
|---|---|---|
| Akademik qeyd: davamiyyət, bal, imtahan, yekun, status əmri, verilmiş sənəd | Q | Saxlama normasını hüquqşünas və arxiv təsdiqləyir |
| Tədris və xidmət: cədvəl, tapşırıq, müraciət, mesajlaşma, bildiriş, planlayıcı | T | 9.6-cı maddədəki əsaslardan hansı olduğunu hüquqşünas təsdiqləyir |
| Zəka Radar: davamiyyət, bal və test cəhdləri əsasında erkən xəbərdarlıq | T | Tutor fəallığını yalnız `ai` razılığı olan tələbə üçün oxuyur (R) |
| AI tutor və kampus köməkçisi | R | Portalda işarə qutusu; `consents` cədvəli |
| Xarici AI xidmətinə göndərmə | R (ayrıca) | Buraxılışda söndürülüb; 14-cü maddə |
| Giriş, sessiya, audit, bütövlük | S | |

### 2.5. Məlumat axınları və alıcılar

| Axın | Haradan → hara | Nə gedir | Sübut |
|---|---|---|---|
| Köçürmə | Köhnə sistem → platforma | Şəxslər, qeydiyyat, davamiyyət, ballar, yekunlar, status əmrləri | `docs/runbooks/cutover.md`, `modules/migration/loaders.py` |
| Gündəlik iş | Şəxs və işçi ↔ platforma | Bütün kateqoriyalar | `tests/security/matrix.json` |
| Daxili alıcılar | Platforma → işçilər | Rol və əhatə daxilində | `tests/security/test_staff_scope.py`, `test_classwork_scope.py` |
| E-poçt | Platforma → universitetin SMTP serveri | Bildirişin mətni. Müraciət yazışmasının, qaytarma, rədd və ləğv səbəbinin, dəstək sorğusunun mətni bildirişə düşmür | `core/mail.py`; ünvan qurulmayıbsa, heç nə göndərilmir |
| Push | Platforma → Google, Mozilla, Apple, Microsoft push xidməti → cihaz | Şifrələnmiş başlıq və portal daxili keçid | `docs/runbooks/push.md` |
| Xarici AI (söndürülüb) | Platforma → provayder | Maskalanmış sual və fənn materialından hissələr | `docs/runbooks/ai.md` §1 |
| Yerli AI modeli (istəyə görə) | Platforma → universitetin daxili serveri | Eyni məzmun; universitetdən çıxmır | `docs/runbooks/ai.md` §2 |
| Dövlət reyestri | Platforma → fayl → «Tələbə-məzun» (əl ilə) | Reyestr və status dəyişiklikləri | `manage.py export --kind registry`, `status-changes` |
| İctimai doğrulama | Platforma → QR kodu oxuyan hər kəs (girişsiz, sürət həddi ilə) | Sənədin adı, reyestr nömrəsi, verilmə tarixi, sahibin baş hərfləri, status; ləğv olunubsa, tarixi və yazılmış səbəbi; əvəz olunubsa, yenisinin nömrəsi və tarixi. Sillabusda şəxs yoxdur | `/verify/{code}` (`legacy/docs.py`, `render_verify`), `data-inventory.md` |
| Vebhuk və ixrac | Platforma → administratorun qoşduğu sistem | `grade.published` (fənn və balların sayı), `exam.released` (imtahan və say), `attendance.barred` (tələbənin id-si və bilet nömrəsi); prodda istənilən açıq https ünvanına, ölkə yoxlanmır | `integration/webhooks.py` |
| SSO (qurularsa) | Platforma ↔ universitetin OIDC provayderi | Giriş sorğusu; provayderdən hesabın identifikatoru, təsdiqlənmiş e-poçt və, ayarlanıbsa, tələbə nömrəsi (`openid email profile` sorğulanır) | `modules/identity/sso.py` |
| Audit ixracı (qurularsa) | Platforma → kənar qovluq və syslog serveri | Audit sətirləri (icraçı, əməl, obyekt, şəbəkə ünvanı; mətndə ad və nömrə ola bilər); syslog UDP ilə, şifrələnmədən | `modules/integrity/export.py`, `docs/runbooks/integrity.md` |
| Ehtiyat nüsxə | Server → ölkə daxilində ikinci host | Şifrələnmiş baza və yükləmələr | `docs/runbooks/backup.md` |

## 3. Məsləhətləşmə

| Kiminlə | Vəziyyət | Nəticə |
|---|---|---|
| Məhsulun sahibi | Aparılıb: 2026-11-21 qərarları | `data-inventory.md`, «Qərarlar» 1–7 |
| Universitetin hüquqşünası | **Aparılmayıb** | `SPEC.md`, açıq sual 10 |
| Tələbələr və ya onların nümayəndələri | **Aparılmayıb**; repozitoriyada qeyd yoxdur | ______ (universitet): kim, nə vaxt, hansı üsulla |
| Müəllimlər və işçilər (həmkarlar təşkilatı) | **Aparılmayıb** | ______ (universitet) |
| AzTU İT və təhlükəsizlik | Qismən: runbook-lar yazılıb, əlaqələr boşdur | `docs/runbooks/incident.md` |
| Kənar təhlükəsizlik mütəxəssisi | **Aparılmayıb**: kənar penetrasiya testi yoxdur | `docs/security/hecvat-lite.md` |
| Fərdi məlumatların qorunması üzrə məsul şəxs | Təyin olunmayıb | `nist-csf-profile.md`, 1-ci nəzarət |

Tövsiyə: pilotdan əvvəl pilot fakültəsinin tələbələri və müəllimləri ilə görüş keçirilsin. Mövzular: Radar, oxşarlıq
işarəsi, imtahan jurnalı, mesajların moderasiyası. Rəylər bu cədvələ yazılsın.

## 4. Zərurilik və mütənasiblik

- **Məqsədə bağlılıq.** Şəxsə aid hər sütunun məqsədi, ixrac şərti, silmə qaydası və müddəti inventardadır. Yeni sütun
  inventara yazılmayınca test keçmir
  (`tests/integration/test_privacy.py::test_every_column_holding_a_person_is_in_the_inventory_and_its_document`).
- **Minimallaşdırma.** Kamera, səs və üz ilə proktorinq yoxdur (`SPEC.md`, «Boundaries»). Radar tutor suallarının
  mətnini oxumur (`legacy/radar.py`). AI hadisələrində sualın mətni saxlanmır (`data-inventory.md`, `ai_events`).
  Planlayıcının köməkçisinə verilən sual heç yerdə saxlanmır
  (`tests/security/test_planner_security.py::test_the_question_is_kept_nowhere`).
- **Razılığın könüllülüyü.** AI-dan imtina portalın qalan hissəsini bağlamır və risk balını qaldırmır
  (`test_privacy.py::test_refusing_the_ai_consent_does_not_raise_the_radar_score`). Geri götürmə söhbətləri dərhal silir
  (`test_the_ai_helpers_answer_only_with_the_current_consent_and_a_withdrawal_closes_them`).
- **Saxlama.** Müddətlər universitetin ayarıdır və gündəlik iş onları tətbiq edir
  (`test_the_retention_job_follows_the_university_settings`). Akademik qeydi heç bir ayar silmir
  (`test_no_retention_setting_removes_the_academic_record_or_its_evidence_and_old_reset_links_go`).
- **Subyektin hüquqları.** Öz məlumatının ixracı: `GET /api/me/export`
  (`test_the_export_holds_every_own_row_and_nothing_else`). Silmə sorğusu: `POST /api/me/erase`, qərarı tədris hissəsi
  verir, administrator vermir (`test_an_approved_deletion_follows_the_inventory_and_is_audited`). Düzəliş: bal üçün
  düzəliş axını (`journal/corrections.py`); profil məlumatı üçün ayrıca özünəxidmət axını yoxlanmayıb.
- **Şəffaflıq.** Məxfilik bildirişi və razılıq mətnləri üç dildədir
  (`test_the_notice_and_the_consent_texts_are_in_three_languages`). Bildirişi hüquqşünas təsdiqləməyib. Bildirişin
  kodunda (`frontend/js/privacy.js`, `modules/identity/privacy.py`) «Radar» sözü axtarışla tapılmadı.
- **Ölkədən kənara ötürmə və alternativlər.** AI üçün susmaya görə oflayn mühərrik işləyir, heç bir mətn platformadan
  çıxmır (`docs/runbooks/ai.md` §1); xarici AI: 5.2-ci bənd, push xidmətləri: 5.8-ci bənd. Proktorinq üçün biometrik
  olmayan rejim seçilib: şəbəkə siyahısı və Safe Exam Browser.

## 5. Yüksək riskli emal: ayrı-ayrı təsvir

### 5.1. Zəka Radar (profilləşdirmə)

Hər tələbə və fənn üzrə 0–100 bal hesablanır: davamiyyət 30, qiymətləndirmə 30, anlayış boşluğu 25, aktivlik 15.
Səviyyələr: «high» ≥ 50, «watch» ≥ 30 (`legacy/radar.py`). Hər balın yanında səbəbləri göstərilir
(`tests/integration/test_radar.py::test_score_is_the_sum_of_its_drivers`).

- **İnsan qərar verir.** Platforma bala görə heç nə etmir. Dəstək planını müəllim və ya dekanlıq göndərir
  (`legacy/r_radar.py`, `POST /api/radar/student/{sid}/plan`; `test_preview_does_not_create_a_plan`). İmtahana buraxılma
  jurnalın qaydasıdır, Radar-ın deyil.
- **Kim görür.** Müəllim yalnız baş müəllimi olduğu fənnin tələbəsini (`r_radar.scope`, `student_access`); dekanlıq yalnız
  öz fakültəsinin tələbəsini (`r_radar.served`); rəhbərlik və administrator bütün universiteti (`VIEW`). Siyahının və tək
  profilin oxunuşu audit jurnalına yazılır (`matrix.json`, `audit_read: risk_list`, `risk_profile`).
- **Bağlanmış uyğunsuzluq.** Bu qiymətləndirmə zamanı məlum oldu ki, dekanlıq Radar-da bütün universitetin tələbələrini
  görür və siyahının oxunuşu auditə düşmür. 2026-12-23-də bağlanıb
  (`tests/security/test_staff_scope.py::test_a_dean_s_office_s_radar_is_its_own_faculty_s`).
- **Tələbə nə görür.** Planın addımlarını görür, balı ekranda görmür (`test_student_sees_the_plan_never_a_risk_score`).
  Bal, səviyyə və səbəblər onun öz ixracındadır (`test_privacy.py::test_the_radar_risk_score_is_in_the_student_s_own_export`).
- **Açıq qalanlar.** Administrator texniki roldur, amma Radar-ı oxuyur və plan göndərə bilir (`r_radar.py`, `ACT`).
  `ai` razılığının mətni Radar-ı adlandırmır (`data-inventory.md`). Balın başqa qərarlarda (təqaüd, intizam) istifadəsini
  qadağan edən yazılı qayda yoxdur.

### 5.2. AI tutor, planlayıcı və tədris sənədləri köməkçisi

- **Susmaya görə** oflayn mühərrik cavab verir. Model yalnız beş şərt birlikdə olduqda çağırılır: operator, prodda
  operatorun icazəsi, administratorun açarı və büdcə, şəxsin razılığı, sual üçün qadağanın olmaması (`docs/runbooks/ai.md` §1).
- **Xarici model buraxılışda söndürülüb** (`docs/runbooks/release-v1.md`, 8-ci bənd;
  `test_privacy.py::test_in_prod_the_external_ai_stays_off_whatever_the_provider_settings_and_consents_say`).
- **Razılıq.** `ai` və `external_ai` ayrıdır. Xidmətin adı və ölkəsi dəyişdikdə razılıq yenidən soruşulur
  (`test_the_notice_names_the_external_service_and_a_new_service_asks_again`). Adı göstərilməyən xidmət işlənmir
  (`test_an_external_service_the_notice_does_not_name_is_not_used`).
- **Nə göndərilir.** Maskalanmış mətn: e-poçt, telefon, FİN, kart, sual verənin adı, istifadəçi adı, tələbə nömrəsi,
  qrup kodu (`test_nothing_leaves_for_the_external_ai_unmasked_even_with_masking_off`). Sualda adı çəkilən başqa şəxs və
  sağlamlıq haqqında sərbəst mətn bu siyahıda yoxdur.
- **Nə qeyd olunur.** Söhbət (`messages`, 180 gün), hadisə (`ai_events`: fənn, rejim, mövzu, ən çox 8 kök; mətn yox),
  sayğac (`ai_usage`). Sualın mətni jurnala, auditə və bildirişə düşmür
  (`test_tutor_security.py::test_a_question_s_and_a_key_s_text_reach_no_log_audit_job_notice_or_event`). Müəllim fərdi
  söhbəti oxumur; analitikada 5 tələbədən az olduqda yalnız «5-dən az» göstərilir (`docs/runbooks/ai.md` §7).
- **Planlayıcı** xarici modeldən heç vaxt soruşmur (`test_planner_security.py::test_an_external_model_is_never_asked`).
  **Tədris sənədləri** köməkçisinə sillabusun həftəsi və fənn materialı gedir; tələbənin adı olan hissə göndərilmir
  (`docs/runbooks/ai.md` §8, `tests/security/test_content_security.py`). **AI qiymət vermir:** balı müəllim yazır
  (`nist-csf-profile.md`, 4-cü nəzarət).

### 5.3. İmtahan və nəzarət

- **İmtahanda kamera, mikrofon və biometrik tanıma yoxdur.** `SPEC.md` bunu «heç vaxt» siyahısına yazır. Server brauzerə kamera və
  mikrofonu qadağan edən başlıq göndərir (`core/web.py`, `Permissions-Policy: camera=(), microphone=()`). Kodda kamera
  və mikrofon çağırışı axtarışla tapılmadı (`backend/`, `frontend/js/`).
- **Nə toplanır.** İmtahan jurnalı (`exam_events`): giriş, cavabın saxlanması, təhvil, nəzarətçinin əməlləri; səhifənin
  özünün bildirdiyi üç siqnal: fokusun itməsi, tam ekrandan çıxış, yenidən qoşulma (`modules/exam/domain.py`, `SIGNALS`);
  şəbəkə hadisələri sorğunun ünvanı ilə (`modules/exam/service.py`: `net.refused`, `net.changed`, `session.refused`).
- **Safe Exam Browser.** Brauzerin açarı yoxlanır, uğursuzluq jurnala yazılır (`tests/integration/test_seb_verify.py`).
  Windows-da SEB 3.x ilə əl sınağı aparılmayıb (`docs/security/threat-model.md`, R4).
- **İnsan qərar verir.** Siqnal lövhədə nişandır və hər növ üzrə hədlənir (`exam/service.signal`). Kodda siqnala görə
  avtomatik nəticə yoxdur. Nəzarətçinin hər əməli səbəb tələb edir və jurnala yazılır
  (`tests/integration/test_proctor.py::test_every_action_needs_a_reason_is_logged_and_works`).
- **Lövhəni kim görür.** Təyin olunmuş nəzarətçilər, fənni tədris edən müəllimlər, tədris hissəsi və administrator; onlar
  oradakı əməlləri də (vaxtı uzatmaq, dayandırmaq, bitirmək) icra edə bilir (`exam/service.may_proctor`, `WATCHERS`). Təyin
  olunmamış nəzarətçi və başqa fənnin müəllimi 404 alır (`test_only_assigned_proctors_reach_the_board`), qalan rollar 403.
  Seminar və ya laboratoriya müəllimi yalnız öz qruplarının tələbələrini görür (`_proctor_scope`). Lövhədə hər tələbənin adı,
  bilet nömrəsi, vəziyyəti, nişanları və cari şəbəkə ünvanı var. Lövhənin oxunuşu audit jurnalına yazılmır (`matrix.json`).
- **Açıq qalanlar.** Jurnal yalnız əlavə olunur və silmədə toxunulmur; içindəki şəbəkə ünvanı akademik qeydlə eyni
  müddətə qalır. İnventarda bu ünvan üçün ayrıca sətir yoxdur. Nişanın özlüyündə pozuntu sayılmadığını yazan imtahan
  qaydası universitetin işidir. Texniki rol olan administratorun lövhəyə girişi haqqında qərar rəhbərliyindir.

### 5.4. Mesajlaşma, moderasiya və insident çıxarışı

- Birbaşa yazışma yalnız müəllimlə onun tələbəsi və işçilər arasındadır; tələbə ilə tələbə arasında birbaşa söhbət yoxdur
  (`SPEC.md`, `messaging`). Sinif söhbətində isə tələbənin mesajını söhbətin açıldığı sinfin (qrup, yarımqrup və ya bütün
  fənn) bütün tələbələri və həmin sinfin müəllimləri oxuyur. Müəllim tələbənin mesajını gizlədə və tələbəni 7 gün susdura
  bilər (`docs/runbooks/messaging-moderation.md`, «Kim nə görür»).
- Administrator və rəhbərlik heç bir mesajı oxumur, yalnız cəmləri görür
  (`tests/security/test_messaging_authz.py::test_the_administrator_the_leadership_and_the_academic_office_reach_nothing`).
- Tədris hissəsi yalnız şikayətin dondurulmuş surətini açır. Surətdə şikayət olunmuş mesaj, onun redaktədən əvvəlki mətni
  və ətrafındakı 5+5 mesaj var; sinif söhbətində şikayətçi və müəllifdən başqa üzvlərin adı «Üzv 1», «Üzv 2» ilə əvəz
  olunur. Şərtlər: yazılı səbəb, prodda ikinci amil, audit, saatda ən çox 30 oxunuş
  (`docs/runbooks/messaging-moderation.md`; `tests/integration/test_messaging_moderation.py`).
- İnsident çıxarışı yalnız əmr sətri ilədir, veb marşrutu yoxdur (`manage.py messaging-extract`). Əmr yalnız saxlamada olan
  insident şikayəti üçün işləyir, aktiv tədris hissəsi hesabı və ən azı 10 simvolluq səbəb tələb edir və audit sətri yazır.
  Tədris hissəsi rəhbərinin yazılı icazəsi təşkilati qaydadır (runbook): kod onu yoxlamır. Çıxarışa yalnız şikayətçinin və
  müəllifin mesajları düşür.
- **Açıq qalanlar.** Mesajlar bazada şifrələnmir, uçdan-uca şifrələmə yoxdur (`data-inventory.md`, «Mesajlaşma»).
  Serverin faylına girişi olan şəxs onları oxuya bilər. Çıxarış faylının sonradan silinməsi insanın işidir.

### 5.5. Qiymət dəftəri və audit jurnalı: silmə hüququ ilə münasibət

Qiymət dəftəri (`grade_events`), imtahan jurnalı və audit yalnız əlavə olunur (`0490`–`0492`, `0301`, `0410`).
Təsdiqlənmiş silmədə akademik qeyd qalır, hesab anonimləşir: ad «#id» olur, e-poçt və parol silinir
(`data-inventory.md`, «Silmə»). Tələbə bileti nömrəsi qalır («Qərarlar», 3). Səhv bal silinmir, düzəliş axını ilə
düzəlir (`tests/integration/test_statements.py`). Audit sətri universitetin müddətindən (susmaya görə 1825 gün) sonra
silinir. Verilmiş sənəddə ad qalır. Bu, şəxsin öz məlumatının silinməsini tələb etmək imkanını dizayn üzrə
məhdudlaşdırır. Platformanın fərziyyəsi: akademik qeyd qanunvericiliyə görə aparılır və saxlanır (inventarda Q kodu). Bu
fərziyyəni, 998-IIIQ-nin silmə tələbinə dair müddəasını və konkret saxlama normasını bu sənədin mənbələri yoxlamayıb:
hüquqşünas təsdiqləməlidir (10-cu bölmə, sual 8). Audit sətri akademik qeyd deyil (`audit.ip`, `audit.user_id`: əsas kodu
S). İmtahan jurnalındakı şəbəkə ünvanı üçün inventarda ayrıca əsas yazılmayıb (5.3). Tələbə bileti nömrəsinin qalması
inventarda yazılmış qərardır («Qərarlar», 3). Müddət hələ təyin olunmayıb: «Qərarlar», 2.

### 5.6. Tibbi arayışlar

Tələbə qayıbın üzrlü hesab edilməsi üçün arayış yükləyir (`0461_request_types.sql`, `absence_excuse`). Xidmətin məxfilik
mətni deyir: «Tibbi sənədləri yalnız dekanlıq görür. Müəllimlər yalnız qayıbın «üzrlü» statusunu görür» (`0463`).

- **Faylı kim açır.** Bu müraciətin faylını yalnız tələbənin öz fakültəsinin dekanlığı açır (`r_core.file_access`;
  `tests/security/test_staff_scope.py`); müəllim aça bilmir
  (`tests/integration/test_security.py::test_teachers_cannot_open_student_files`). Sağlamlıq sənədi başqa müraciətlərə də
  əlavə oluna bilər və orada addımı olan rol da faylı öz əhatəsində açır: imtahanın başqa vaxta keçirilməsində kafedra
  müdiri, akademik məzuniyyətdə və sosial təqaüddə tədris hissəsi (`0461_request_types.sql`, `step_roles`).
- **Müraciətin özünü kim oxuyur.** Səbəbi, tələbənin izahını, faylların adını və yazışmanı tələbə və addımların icraçıları
  (öz əhatəsində) oxuyur. Administrator və rəhbərlik yalnız növü, tarixləri və mərhələləri görür (`r_services._outline`).
  Tək müraciətin və növbənin oxunuşu audit jurnalına yazılır (`audit_read: request`, `request_list`;
  `test_reading_the_queue_is_audited_and_one_s_own_list_is_not`).
- Başqasının faylının oxunuşu audit jurnalına yazılır (`matrix.json`, `audit_read: file`). Keçid birdəfəlikdir və
  5 dəqiqə qüvvədədir (`doc_keys`).
- **Bağlanmış uyğunsuzluqlar (2026-12-23).** Bu qiymətləndirmə zamanı məlum oldu ki, administrator müraciətin əlavə faylını
  açır, administrator və rəhbərlik müraciətin mətnini oxuyur, yazışmanın ilk 80 və qaytarma, rədd səbəbinin ilk 90 simvolu isə bildirişə və e-poçta düşür.
  İndi administrator yalnız dəstək sorğusunun ekran görüntüsünü açır
  (`test_security.py::test_the_administrator_opens_a_ticket_s_screenshot_but_no_request_attachment`), müraciətin mətni bu iki
  rola və bildirişə çatmır (`test_staff_scope.py::test_leadership_and_admin_follow_every_request_but_never_read_it`).
- **Açıq qalanlar.** Arayışın ayrıca saxlanma müddəti yoxdur («bağlı qeyd qədər»). Fayl diskdə şifrələnmir; diskin
  şifrələnməsi hostun işidir (`nist-csf-profile.md`, 13-cü nəzarət). Yüklənmiş fayllarda zərərli proqram yoxlaması
  yoxdur (19-cu nəzarət). Verilmiş sənədin adı özü məlumat daşıya bilər (məsələn, akademik məzuniyyət haqqında) və onu
  administrator və rəhbərlik reyestrdə görür. Sağlamlıq məlumatının 998-IIIQ-dəki statusu bu sənədin mənbələrində yoxlanmayıb.

**Üz fotoşəkli.** Tələbə biletinin bərpası xidməti 3×4 fotoşəkil tələb edir (`0461_request_types.sql`, `student_card`).
Tədqiqat sənədinə görə 9.5-ci maddə üz təsvirini əhatə edir (`01-azerbaycan-bazar-ve-qanun.md`, §3). Platforma şəkildən üz
tanıma aparmır, amma şəkli saxlayır. Hüquqşünasın rəyinə (10-cu bölmə, sual 6) qədər xidmət prodda açılmamalıdır (susmaya görə bağlıdır); rəydən sonra
inventarın 15-ci maddə xülasəsi və qeydiyyat ərizəsi ona uyğunlaşdırılır.

### 5.7. Tapşırıqlarda oxşarlıq işarəsi

İş hər təhvilin mətnindən heşlər saxlayır və iki iş eyni fayldırsa və ya mətnin ≥ 85%-i ortaqdırsa, işarə yaradır
(`data-inventory.md`). İşarə müəllim üçün ipucudur, qərar deyil. Tələbənin heç bir cavabında görünmür
(`tests/integration/test_similarity.py::test_no_student_answer_carries_a_hint`). Başqa sinfin tələbəsi adlandırılmır
(`test_the_same_file_in_two_classes_is_a_hint_naming_only_whom_the_teacher_teaches`). İşarə 365 gündən sonra silinir.
Mətn kənar xidmətə göndərilmir. **Açıq qalan:** tələbə işarədən xəbər tutmur və o, ixraca daxil edilmir. Buna görə
işarənin sübut olmadığını və tələbənin izahat hüququnu yazan qayda lazımdır.

### 5.8. Push bildirişləri

Abunə yalnız şəxsin düyməni basması ilə yaranır (`docs/runbooks/push.md`). Bildiriş brauzerin push xidmətindən keçir:
Google, Mozilla, Apple və ya Microsoft. Yük RFC 8291 ilə şifrələnir (`tests/unit/test_webpush.py`): xidmət mətni
oxumur, amma abunənin ünvanını, vaxtı və ölçünü görür. Başlıqda bal, rəy, mesajın mətni və başqa tələbənin adı olmur
(`tests/integration/test_push_outbox.py`, `comms.domain.PUSH_TITLE`). Abunə çıxışda və parol dəyişdikdə silinir.
**Açıq qalan:** bu xidmətlər ölkədən kənardadır; 14-cü maddənin tətbiqini hüquqşünas qiymətləndirir.

### 5.9. İşçi girişi və əhatələr

Hər marşrutun kimə açıq olduğu bir fayldadır və test onu yoxlayır (`tests/security/test_authz_matrix.py`). Dekanlıq və
kafedra müdiri yalnız əhatəsini görür; əhatədən kənar id mövcud olmayan id kimi cavablanır
(`tests/security/test_grade_integrity.py`, SA-18). İşçi rolları ikinci amilsiz daxil ola bilmir
(`tests/integration/test_mfa.py`). Administrator akademik qeydi yazmır (`0496`). İşçi hesabına giriş vermək iki
administratorun işidir (`tests/integration/test_admin_requests.py`). Qəbul olunmuş risklər: iki administratorun və ya
üç vəzifəli şəxsin sözləşməsi, 5 dəqiqəlik təsdiq müddətində XSS (`threat-model.md`, R6, R7).

### 5.10. Köhnə sistemlərdən köçürmə

İdxal faylları repozitoriyaya daxil edilmir; testlər sintetik fayllarla işləyir (`tests/fixtures/make_fixtures.py`).
Hər faylın SHA-256-sı və idxal edən işçi qeyd olunur (`migration_files`). Yazan idxaldan əvvəl sınaq icrası və sonra
uzlaşdırma var (`manage.py reconcile`, `tests/migration/`). Silinmiş hesab təkrar idxalla geri qayıtmır
(`test_privacy.py::test_a_users_import_never_brings_an_erased_account_back`). **Açıq qalanlar:** ixrac fayllarının
harada, nə qədər saxlanacağı və necə silinəcəyi yazılmayıb (`docs/runbooks/cutover.md`: «Fayllar dəyişməz saxlanır»).
Köhnə sistemlərin tam siyahısı və oradakı məlumatın taleyi məlum deyil (`SPEC.md`, açıq sual 1, 2).

### 5.11. Ehtiyat nüsxələr

Baza və yükləmələr AES-256-CBC ilə şifrələnir, açar serverdən və nüsxələrdən kənarda saxlanır (`docs/runbooks/backup.md`;
`tests/migration/test_backup_restore.py::test_the_backup_files_hold_no_plaintext`). Saxlama: son 24 saat, 7 gün, 4 həftə.
Silinmiş məlumat nüsxədə nüsxənin öz müddəti qədər qalır (`data-inventory.md`, «Mesajlaşma»). **Açıq qalanlar:** ikinci
host təyin olunmayıb (`release-v1.md`, №1). Hədəf serverdə bərpa sınağı aparılmayıb (`nist-csf-profile.md`, 29-cu
nəzarət). Bərpadan sonra təsdiqlənmiş silmələrin təkrar tətbiqi üçün prosedur tapılmadı.

## 6. Risklər, tədbirlər və qalıq risk

Risk şəxsə olan zərərdir, təşkilata yox. **Ehtimal:** aşağı, orta, yüksək. **Ağırlıq:** aşağı (narahatlıq), orta
(təhsilə və ya nüfuza real təsir), ağır (geri qaytarılması çətin zərər). **Qalıq:** mövcud tədbirlərdən sonrakı səviyyə.

| № | Şəxsə risk | Kimə | Ehtimal | Ağırlıq | Mövcud tədbir (sübut) | Qalıq | Nə lazımdır, kimdən |
|---|---|---|---|---|---|---|---|
| D-01 | Radar yanlış və ya qərəzli nişan verir; müəllimin münasibəti dəyişir; tələbə bunu bilmir | Tələbələr | Orta | Orta | Səbəbli bal (`test_score_is_the_sum_of_its_drivers`); az məlumatda xəbərdarlıq yoxdur (`test_no_alarm_from_too_little_data`); üzrlü qayıb sayılmır (`test_excused_absences_never_count`); planı insan göndərir (`r_radar.py`); dekanlıq yalnız öz fakültəsini görür, siyahının və profilin oxunuşu auditdədir (`test_staff_scope.py`, `matrix.json`); bal ixracdadır (`test_privacy.py`) | Orta | Bildirişdə Radar-ın adlandırılması (hüquqşünas). Balın təqaüd, intizam və buraxılma qərarında işlənməməsi haqqında yazılı qayda (rəhbərlik). Pilotda modelin real məlumatla yoxlanması (universitet, tərtibatçı). Administratorun girişi haqqında qərar (rəhbərlik) |
| D-02 | Sualın mətni ölkədən kənar AI xidmətinə gedir | AI-dan istifadə edənlər | Aşağı (söndürülüb) | Orta | Prodda operatorun açarı (`test_prod_without_the_operator_s_switch_sends_no_request`); ayrıca razılıq, ad və ölkə (`test_the_external_ai_is_called_only_with_a_consent_to_the_current_text`); maskalama (`test_nothing_leaves_for_the_external_ai_unmasked_even_with_masking_off`) | Aşağı; açılsa orta | Açılmazdan əvvəl: provayderlə müqavilə, 14-cü maddə üzrə rəy, bu sənədə yenidən baxış (rəhbərlik, hüquqşünas). Sərbəst mətndəki başqa şəxs maskalanmır: istifadəçiyə xəbərdarlıq (tərtibatçı) |
| D-03 | AI razılığı etibarsız sayılır; söhbətlər əsassız saxlanmış olur | AI-dan istifadə edənlər | Orta | Aşağı | Versiyalı razılıq qeydi (`consents`, `0400_privacy.sql`); geri götürmə söhbətləri silir (`test_a_withdrawal_deletes_the_tutor_events_and_keeps_the_counts_without_the_person`); 180 gün (`test_the_chat_purge_keeps_the_period_the_notice_shows`) | Orta | 8-ci maddənin «yazılı forma» tələbi üzrə rəy (hüquqşünas). Rəy mənfidirsə, köməkçilər yeni üsula qədər bağlanır («Qərarlar», 1) |
| D-04 | İmtahan nişanı yanlış şübhə doğurur; şəbəkə ünvanı uzun müddət saxlanır | İmtahan verən tələbələr | Orta | Orta | Kamera və biometriya yoxdur (`core/web.py`, `SPEC.md`); nişan hədlənir, avtomatik nəticə yoxdur (`exam/service.signal`); səbəbli və jurnallı əməl (`test_proctor.py`); dəyişməz zəncir (`test_exam_verify.py`) | Orta | İmtahan qaydasında nişanın statusu və apellyasiya (rəhbərlik). SEB əl sınağı (sahib). Jurnaldakı ünvanın müddəti və inventara yazılması (hüquqşünas, tərtibatçı) |
| D-05 | Şəxsi yazışmanı icazəsiz şəxs oxuyur | Tələbələr, müəllimlər, işçilər | Aşağı | Ağır | Administrator və rəhbərlik oxumur (`test_messaging_authz.py`); moderasiya səbəb, ikinci amil və auditlə (`test_messaging_moderation.py`); mətn bildirişə, push-a və AI-a getmir (`test_messaging_privacy.py`); silinmiş mətn 30 gündən sonra silinir | Orta | Bazada şifrələmə yoxdur: serverə girişi olanların siyahısı və diskin şifrələnməsi (AzTU İT). İstifadəçiyə «uçdan-uca şifrələmə yoxdur» bildirişi (hüquqşünas, tərtibatçı). Çıxarış faylının silinmə aktı (tədris hissəsi) |
| D-06 | Şəxs qeydini sildirə bilmir; səhv qeyd uzun müddət qalır | Tələbələr, işçilər | Yüksək (dizayn) | Aşağı | Silmə inventara görə, anonimləşdirmə ilə (`test_an_approved_deletion_follows_the_inventory_and_is_audited`); düzəliş axını (`test_statements.py`); audit müddətlə silinir (`test_the_retention_job_follows_the_university_settings`) | Orta | Akademik qeydin saxlanma müddəti (arxiv, hüquqşünas). Silmədən imtinanın yazılı əsası və tələbə bileti nömrəsinin qalması üzrə rəy (hüquqşünas) |
| D-07 | Sağlamlıq məlumatını lazım olmayan şəxs oxuyur və ya o, lüzumsuz uzun saxlanır | Arayış yükləyən tələbələr | Orta | Ağır | Müəllim və administrator faylı açmır, administrator və rəhbərlik müraciətin mətnini oxumur (`test_teachers_cannot_open_student_files`, `test_leadership_and_admin_follow_every_request_but_never_read_it`, `test_the_administrator_opens_a_ticket_s_screenshot_but_no_request_attachment`); dekanlıq yalnız öz fakültəsi (`test_staff_scope.py`); oxunuş auditi (`matrix.json`); birdəfəlik keçid (`doc_keys`); nüsxə şifrəlidir (`test_backup_restore.py`) | **Yüksək** | Arayışın müddəti və qərardan sonra silinməsi (hüquqşünas). Hüquqi əsas (hüquqşünas). Diskin şifrələnməsi (AzTU İT) |
| D-08 | Oxşarlıq işarəsi əsassız plagiat ittihamına çevrilir | Tələbələr | Orta | Orta | İşarə yalnız müəllimə, tələbənin cavabında yoxdur (`test_no_student_answer_carries_a_hint`); tapşırığın mətnini təkrarlayan oxşarlıq sayılmır (`test_alike_texts_are_a_hint_texts_that_repeat_the_task_are_not`); 365 gün (`test_old_hints_and_work_files_follow_the_retention`) | Orta | Akademik dürüstlük qaydası: işarə sübut deyil, tələbə dinlənilir (rəhbərlik). Bildirişdə oxşarlıq yoxlamasının qeydi (hüquqşünas) |
| D-09 | Push xidməti bildirişin vaxtını və cihazı görür; kilid ekranında başlıq görünür | Push-u açanlar | Orta | Aşağı | Yalnız şəxsin seçimi ilə; şifrələmə (`test_webpush.py`); başlıqda bal və mətn yoxdur (`test_push_outbox.py`); yalnız tanınan xidmətlər (`comms/domain.endpoint_host`, `test_push_api.py`) | Aşağı | Bildirişdə xidmətlərin adı və 14-cü maddə üzrə rəy (hüquqşünas) |
| D-10 | İşçi əhatəsindən kənar məlumatı oxuyur və ya ələ keçirilmiş hesabla dəyişir | Hamı | Orta | Ağır | Marşrut matrisi (`test_authz_matrix.py`); əhatələr (`test_staff_scope.py`, `test_classwork_scope.py`, `test_grade_integrity.py`); ikinci amil (`test_mfa.py`); təkrar təsdiq (`test_stepup_limits.py`); iki administrator (`test_admin_requests.py`) | Orta | Rolların verilməsi, geri alınması və dövri baxışı proseduru; işçilərin təlimi (universitet; `nist-csf-profile.md`, 23) |
| D-11 | Köhnə sistemin ixrac faylları nəzarətsiz qalır və ya səhv şəxsə bağlanır | Tələbələr, işçilər | Orta | Orta | Fayllar repozitoriyada deyil (`make_fixtures.py`); SHA-256 və icraçı (`migration_files`); sınaq icrası və uzlaşdırma (`tests/migration/`); imtahan zamanı idxal yoxdur (`test_etl.py`) | Orta | Faylların yeri, müddəti və silinmə aktı; köhnə sistemdəki məlumatın taleyi (AzTU İT, hüquqşünas) |
| D-12 | Ehtiyat nüsxə oğurlanır; silinmiş məlumat nüsxədən geri qayıdır | Hamı | Aşağı | Ağır | Şifrələmə, açar kənarda (`test_the_backup_files_hold_no_plaintext`, `backup.md`); sessiya heşi, şifrəli TOTP (`test_sessions.py`, `tests/security/test_registry_seal.py`); 4 həftəlik saxlama | Orta | İkinci host və açarın iki saxlayıcısı (sahib, AzTU İT). Hədəf serverdə bərpa sınağı. Bərpadan sonra silmələrin təkrarı proseduru (tərtibatçı) |
| D-13 | Sızma və ya uzun kəsinti: tək server, kənar sınaq yoxdur, insident hazırlığı natamamdır | Hamı | Orta | Ağır | CI-da skanlar (`.github/workflows/security.yml`); daxili baxışlar (`docs/security/review-log.md`); təhdid modeli; insident runbook-u (`docs/runbooks/incident.md`) | **Yüksək** | Kənar penetrasiya testi (sahib; `release-v1.md`, 9). İnsident əlaqələri və bildiriş müddəti (sahib, hüquqşünas). Diskin şifrələnməsi (AzTU İT). Masaüstü məşq. Yüklənən fayllarda zərərli proqram yoxlaması |
| D-14 | Planlayıcının xəbərdarlığı yanlış və ya narahatedicidir | Tələbələr | Aşağı | Aşağı | Yalnız tələbənin özü görür (`test_planner_security.py::test_no_other_role_reaches_a_planner_route`); qərar vermir, bildirişdə rəqəm yoxdur (`tests/integration/test_planner_warnings.py`); bildirişlər söndürülə bilir (`tenant.planner.notices`) | Aşağı | Yoxdur |
| D-15 | Tədris sənədi köməkçisi tələbə məlumatını modelə ötürür | Tələbələr | Aşağı | Aşağı | Mənbə yalnız fənn materialıdır; tələbənin adı olan hissə göndərilmir (`ai.md` §8, `test_content_security.py`); iz mətnsizdir | Aşağı | Xarici model açılarsa, D-02 ilə birlikdə baxılır |
| D-16 | Şəxs emaldan düzgün xəbərdar edilmir; sistem qeydiyyatsız işləyir | Hamı | Yüksək (hazırda açıqdır) | Orta | Üç dildə bildiriş və razılıq mətnləri (`test_the_notice_and_the_consent_texts_are_in_three_languages`); inventar (`data-inventory.md`) | **Yüksək** | 15-ci maddə üzrə dövlət qeydiyyatı. Bildirişin və razılıq mətnlərinin təsdiqi. Emal müqaviləsi. Məsul şəxsin təyini (rəhbərlik, hüquqşünas) |
| D-17 | İşçinin fəaliyyəti izlənir və bu qeydlər əmək münasibətində (qiymətləndirmə, intizam) istifadə olunur; işçi izləmənin həcmini tam bilmir | Müəllimlər, işçilər | Orta | Orta | Audit yalnız əlavə olunur və müddətlə silinir (`0410`, `test_the_retention_job_follows_the_university_settings`), onu administrator və rəhbərlik oxuyur və başqasının sətirlərinin oxunuşu özü auditə düşür (`matrix.json`, `audit_read: audit`); fəaliyyət qeydi 365 gün (`data-inventory.md`, `events`); bütövlük xəbərdarlığı universitet üzrə tədris hissəsinə, kritik olanda və ya icraçı tədris hissəsindən olanda rəhbərliyə və təhlükəsizlik əlaqəsinə də gedir (`integrity/service.recipients`); məxfilik bildirişi giriş və audit jurnallarını adlandırır | Orta | İşçilərə yazılı bildiriş: nə qeyd olunur (fəaliyyət qeydi və bütövlük xəbərdarlıqları da daxil), kim oxuyur, nə qədər saxlanır (hüquqşünas, rəhbərlik). Qeydlərin əmək qərarlarında istifadəsi haqqında daxili qayda (rəhbərlik). Həmkarlar təşkilatı ilə məsləhətləşmə (3-cü bölmə). Hüquqi sual 14 |

## 7. Hələ olmayanlar və şərtlər

**Real tələbə məlumatından əvvəl:**
1. 15-ci maddə üzrə dövlət qeydiyyatı və ya qeydiyyatın tələb olunmadığı haqqında yazılı rəy (D-16).
2. Məxfilik bildirişinin və razılıq mətnlərinin hüquqşünas tərəfindən təsdiqi; bildirişə Radar, oxşarlıq yoxlaması,
   push xidmətləri və mesajların şifrələnmədiyi yazılır (D-01, D-05, D-08, D-09).
3. Tibbi arayışın saxlanma müddəti və hüquqi əsası təyin olunur (D-07).
4. Universitetlə təchizatçı arasında məlumatların emalı haqqında müqavilə; məsul şəxsin təyini (D-16).
5. İnsident əlaqələri, pozuntuda bildiriş qaydası və müddəti; hədəf server, ikinci host, disk şifrələməsi, açarların
   saxlayıcıları, hədəf serverdə bərpa sınağı (D-12, D-13).
6. Radar balının istifadəsi və oxşarlıq işarəsi üzrə yazılı daxili qayda (D-01, D-08).
7. Pilot fakültəsinin tələbələri və müəllimləri ilə görüş (Radar, oxşarlıq işarəsi, imtahan jurnalı, mesajların
   moderasiyası); rəylər 3-cü bölmənin cədvəlinə yazılır.
8. 3×4 fotoşəklin statusu üzrə rəy; ona qədər `student_card` xidməti açılmır (D-16).

**Pilot zamanı, növbəti dalğadan əvvəl:** kənar penetrasiya testi; SEB ilə ilk imtahandan əvvəl əl sınağı; Radar-ın real
məlumatla yoxlanması; qalan fakültələrin tələbə və işçiləri ilə məsləhətləşmə; akademik qeydin saxlanma müddəti.

**Bu sənədə yenidən baxmadan edilməməlidir:** xarici AI xidmətinin açılması; kamera, səs və ya üz ilə nəzarət; Radar
balının hər hansı qərarda avtomatik istifadəsi; qəbul və ya məzun modulunun əlavə olunması.

## 8. Nəticə və imza

| Bənd | Qeyd | Kim | Tarix |
|---|---|---|---|
| Tədbirlər təsdiqləndi (7-ci bölmə) | ______ | ______ (universitet) | ______ |
| Qalıq risklər qəbul edildi: D-__ | ______ | ______ (universitet) | ______ |
| Qalıq risklər rədd edildi: D-__ | ______ | ______ (universitet) | ______ |
| Hüquqşünasın rəyi | Qəbul / şərtlə / rədd: ______ | ______ (universitet) | ______ |
| Məsul şəxsin rəyi (təyin olunubsa) | ______ | ______ (universitet) | ______ |
| Subyektlərlə məsləhətləşmənin nəticəsi | ______ | ______ (universitet) | ______ |
| Yekun qərar: emal başlaya bilər / şərtlə / başlaya bilməz | ______ | ______ (universitet) | ______ |
| Bu sənədi yeniləməyə cavabdeh | ______ | ______ (universitet) | — |

Yüksək qalıq risk (D-07, D-13, D-16) azaldılmadan qəbul edilərsə, səlahiyyətli dövlət orqanı ilə əvvəlcədən
məsləhətləşmənin tələb olunub-olunmadığını hüquqşünas müəyyən edir.

## 9. Yenidən baxış

Dövri baxış: ildə bir dəfə; ilk baxış pilotun sonunda, tarix ______ (universitet).

Növbədənkənar baxış: AI modeli açıldıqda və ya provayder, ölkə dəyişdikdə; yeni modul, məlumat kateqoriyası və ya
alıcı əlavə olunduqda (`test_privacy.py` yeni sütunu göstərir); köçürmənin hər dalğasından və SEB rejimli ilk imtahandan
əvvəl; hostinq və ya ehtiyat nüsxənin yeri dəyişdikdə; 1-ci səviyyəli insidentdən (`docs/runbooks/incident.md`) və kənar
penetrasiya testindən sonra; qanunvericilik və ya səlahiyyətli orqanın tələbi dəyişdikdə.

## 10. Hüquqşünas üçün: boş yerlər və açıq suallar

**Boş yerlər (universitet doldurur):**

1. Tələbələrin, müəllimlərin və işçilərin sayı; yetkinlik yaşına çatmamış tələbələrin olub-olmaması (2.2).
2. Məsləhətləşmə: kimlə, nə vaxt, nəticəsi (3). İmza cədvəlindəki adlar, vəzifələr, tarixlər (8); ilk baxışın tarixi (9).
3. Hədəf server, ikinci host, açarların saxlayıcıları (`release-v1.md`, №1; `SPEC.md`, açıq sual 3, 20); insident
   əlaqələri (`incident.md`); fərdi məlumatların qorunması üzrə məsul şəxs.
4. Akademik qeydin saxlanma müddəti: işlər nomenklaturası üzrə («Qərarlar», 2).

**Açıq hüquqi suallar:**

1. 15-ci maddə: sistem qeydiyyata alınmalıdırmı, hansı orqanda, emaldan nə qədər əvvəl? Tədqiqat sənədi maddəni
   oxuyub, qeydiyyat həddi haqqında qərarları oxumayıb.
2. 8-ci maddə: portaldakı işarə qutusu «yazılı forma» tələbini ödəyirmi («Qərarlar», 1)?
3. 9.6-cı maddə: akademik qeydin və tədris xidmətinin razılıqsız emalı hansı əsasa söykənir?
4. Zəka Radar: profilləşdirmə razılıqsız (T) aparıla bilərmi? `ai` razılığının mətni tutor fəallığının Radar-da
   oxunmasını əhatə edirmi? Qanunda avtomatlaşdırılmış qərar haqqında müddəa varmı?
5. Sağlamlıq məlumatı: tibbi arayışın emalı üçün əsas, saxlanma müddəti və kimin oxuya biləcəyi.
6. 9.5-ci maddə: tələbə bileti üçün 3×4 fotoşəkil biometrik məlumat sayılırmı? Sayılırsa, hansı şərtlə emal olunur?
7. 14-cü maddə: push xidmətlərinə abunə ünvanının verilməsi və xarici AI xidməti ölkədən kənara ötürmədirmi; hansı
   razılıq və ya müqavilə tələb olunur? SSO provayderi, bulud SMTP və vebhuk ünvanı ölkədən kənardadırsa, eyni sual onlara
   da aiddir.
8. Silmə hüququ: akademik qeydin, imtahan jurnalının, audit sətrinin və tələbə bileti nömrəsinin saxlanması silmə
   sorğusuna qarşı əsaslıdırmı? İmtahan jurnalındakı və auditdəki şəbəkə ünvanının müddəti nə qədər ola bilər?
9. Məlumat pozuntusu: subyektə və dövlət orqanına bildiriş öhdəliyi və müddəti. Qanunun oxunmuş maddələrində müddət
   tapılmayıb (`incident.md`).
10. Mesajların moderasiyası və insident çıxarışı: yazışmanın sirri haqqında qanunvericiliyə uyğundurmu? Çıxarış kimə
    verilə bilər?
11. «Mülkiyyətçi» və «operator» rolları: universitet və təchizatçı arasında bölgü; emal müqaviləsinin məcburi şərtləri.
12. Məlumatın ölkə daxilində saxlanması tələbi varmı? Oxunmuş maddələrdə görünməyib; 718 nömrəli Fərmanın universitetə
    tətbiqi aydın deyil (`01-azerbaycan-bazar-ve-qanun.md`, §3).
13. Yüksək qalıq risk qaldıqda dövlət orqanı ilə əvvəlcədən məsləhətləşmə tələb olunurmu?
14. İşçilərin fəaliyyət qeydi (audit, fəaliyyət jurnalı) üçün əmək qanunvericiliyindən irəli gələn tələb varmı?

## 11. Mənbələr və bu sənədin hədləri

Mənbələr: `docs/privacy/data-inventory.md`, `docs/research/01-azerbaycan-bazar-ve-qanun.md` §3, `docs/security/`,
`docs/runbooks/`, `SPEC.md`, kod və testlər. Hədlər:

- Qanunun mətni bu sənəd üçün yenidən oxunmayıb. Maddələr (8, 9.5, 9.6, 14, 15) tədqiqat sənədinin yoxlanmış
  xülasəsinə əsaslanır; həmin sənəd uzun qanunları açar sözlərlə oxuduğunu yazır.
- Test adları sübut kimi göstərilir. Bu sənəd üçün bütün test dəsti işlədilməyib; yalnız 5.1 və
  5.6-cı bəndlərdəki düzəlişlərin testləri icra olunub.
- Platforma real məlumatla işləməyib: ehtimal qiymətləri mühakimədir, ölçmə deyil.
- Sənəd hüquqi rəy deyil.
