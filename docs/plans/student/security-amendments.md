# Tələbə köməkçisi (Task 54): təhlükəsizlik düzəlişləri

Tarix: 2026-12-22. Baxılan: `final-plan.md` və `decisions.md` (baza `386cdf0`, plan `db87b8a`), kod (`legacy/common.py`,
`core/web.py`, `core/security.py`, `modules/{timetable,classwork,journal,exam,qa,comms,ai,identity}`, `legacy/r_radar.py`,
`legacy/radar.py`, `legacy/store.py`, `frontend/sw.js`). Şübhəli nöqtələr `HEAD`-in ayrıca surətində (demo, port 5580 və
bazanın surəti üzərində skript) sübut olunub: §0.

Bu sənəd planı əvəz etmir, ona əlavədir. Ziddiyyətdə bu sənəd əsasdır. Hər düzəlişin id-si `STA-nn`-dir. P0: onsuz paket
təhvil verilmir. P1: proqram bitənə qədər qurulur. Testlər, başqa yer yazılmayıbsa,
`tests/security/test_planner_security.py`-dədir (planın A-04-ü).

## 0. Sübut olunanlar (kod və işləyən surət)

| № | İddia | Sübut | Nəticə |
|---|---|---|---|
| P1 | Sessiyada yaradılan lent sessiyadan sonra da işləyir, sahibinə heç nə deyilmir | surətdə: `POST /api/me/calendar` → çıxış (`/api/me` 401) → `GET /ical/{token}` 200, 141 hadisə; `notifications`-da yeni sətir yoxdur, yalnız `audit: calendar_feed new` (`timetable/service.py:356`) | oğurlanmış sessiya daimi oxu qazanır; `feed_extra` bunun dəyərini artırır: STA-20, STA-21 |
| P2 | `exam.dates_for` siyahıya (roster) baxmır | `exam/repo.py:45` yalnız fənn və status; surətdə 2-ci cəhd imtahanı (siyahıda yalnız başqa tələbə) `aysel`-in `my_work.exams`-ində çıxır | planner belə imtahana hazırlıq bloku təklif edər və lentə yazar: STA-06 |
| P3 | `ai` razılığının mətni yalnız «suallarım və söhbətlərim», «AI tutor və kampus köməkçisi»dir | `identity/privacy.py:24` | cədvəl sətirlərinin modelə verilməsini örtmür (D16-nın öz məntiqi): STA-30 |
| P4 | Gündəlik sual limiti `planner` kanalını saymır | `ai/repo.py:45` | planın AI-01-i doğrudur; STA-33 sıranı dəqiqləşdirir |
| P5 | Push başlığı `PUSH_TITLE`-da olmayan növ üçün növün adıdır, mətn boşdur | `comms/service.py:469–471` | fənn və rəqəm getmir; amma kilid ekranında «Erkən xəbərdarlıqlar» sözü özü məlumatdır: STA-23 |
| P6 | Lentin yolu giriş jurnalına yazılmır; cavab `Cache-Control: private` | `core/web.py:378`; surətdə başlıq `private, max-age=900` | əlavə nəzarət lazım deyil |
| P7 | iCal mətni qaçırılır (`\r` silinir, `\n`, `;`, `,` qaçır) | `timetable/domain.py:740` | başlıqla sətir yeridilmir; `UID` qaçırılmır: STA-22 |
| P8 | API cavabları `no-store`, service worker keş saxlamır | `core/web.py:538`, `frontend/sw.js:3` | ortaq cihazda çıxışdan sonra planner cavabı qalmır; STA-44 brauzer yaddaşını bağlayır |
| P9 | `audit` cədvəlini admin və rəhbərlik oxuyur; izlənən imtina hər 4xx-dir | `legacy/common.py:371–392` | planner yolunu `TRACED_WRITES`-a əlavə etmək tələbənin gündəlik davranışını audita yazar: STA-05 |
| P10 | `events` sətri yalnız işləyicinin adını saxlayır, şəxs üzrə oxuyan marşrut yoxdur | `legacy/common.py:340`; `FROM events` yalnız `insight/repo.py`-də (saylar) | əlavə nəzarət lazım deyil; STA-04 işləyici adını neytral saxlayır |
| P11 | Dəstək planının sətrində `risk_before`, `level_before`, `drivers`, `note` var | `0001_baseline.sql:70`; `r_radar.py:61` tələbəyə ilk üçünü vermir | `radar.open_plans` açıq açar siyahısı ilə qurulmalıdır: STA-08 |
| P12 | Qaytarılmış işin balı yenidən işləməyə göndəriləndə tələbədən gizlənir | `classwork/domain.py:139` (`returned_at and not revision_at`) | `returned_scores` eyni şərti işlətməlidir: STA-09 |
| P13 | CSRF: yazı sorğuları `cross_site` yoxlamasından keçir, gövdə JSON olmalıdır | `core/web.py:389–396` | əlavə nəzarət: GET heç nə dəyişməsin (planın PL-09-u) |
| P14 | Yüklənən fayl yoxdur | planın marşrut cədvəli | STA-45 testlə bərkidir |

## 1. Kim nəyi oxuyur və dəyişir

| Aktor | Planla çata bilər | Qalan risk → düzəliş |
|---|---|---|
| Tələbə | yalnız öz sətirləri | yad, qaralama və ya siyahıdan kənar elementi `ref` ilə yoxlamaq (STA-01, STA-06); çatı ümumi həll maşını kimi işlətmək (STA-31); yazı ilə bazanı doldurmaq (STA-03) |
| Başqa qrupun müəllimi, öz müəllimi | heç nə (403) | xəbərdarlığın mesaj və ya qəbul yazılışı ilə müəllimə sızması (STA-11); səhv davamiyyət yazısı ilə kütləvi yanlış xəbərdarlıq (STA-12) |
| Dekanlıq, kafedra müdiri, akademik ofis | heç nə | planner sətrinin buraxılış qərarına mənbə olması (STA-13) |
| Admin, rəhbərlik | heç nə | `audit` vasitəsilə tələbənin davranışı (STA-05); söndürmə açarı (STA-40) |
| Baza və ya ehtiyat nüsxəyə çıxışı olan | bütün cədvəllər (mövcud risk) | `planner_warnings.facts` balın ikinci surətidir (STA-10, STA-13) |
| Oğurlanmış sessiya | tələbənin gördüyü hər şey (qiymət səhifəsi kimi) | daimi lent (STA-20, STA-21); səssiz susdurma (D7 sətri qalır) |
| Təqvim xidməti (lenti oxuyan) | dərs, qəbul görüşü; razılıqla son vaxt, imtahan, blok | dəstək planının və gecikmənin izi (STA-22) |
| Kilid ekranına baxan | növün adı | «xəbərdarlıq» sözü (STA-23) |
| Müəllimin yazdığı başlıq (inyeksiya) | modelə gedən sətir | STA-32 |
| XSS, açıq yönləndirmə | cavabdakı keçidlər, modelin mətni | STA-34, STA-14 |

## 2. Düzəlişlər

### 2.1 Obyekt səviyyəsi, rol, iz

| id | P | Təhdid | Tələb olunan nəzarət | Sübut edən test | Paket |
|---|---|---|---|---|---|
| STA-01 | P0 | `POST /api/planner/blocks` və `PUT /api/planner/skips` `ref`-i ilə yad və ya gizli elementin varlığını öyrənmək. Planın PL-05-i «yad və ya bağlı element»i 400/409 siyahısına yazır: bu, mövcud olmayan id-dən fərqli cavabdır | `ref` yalnız tələbənin **indiki** element siyahısında axtarılır (`my_work` sətirləri, STA-06 imtahanları, `open_plans` addımları). Siyahıda yoxdursa: bir 404, bayt-bayt eyni. 409 yalnız tələbənin öz, amma bağlanmış elementinə verilir. `kind` ∈ {`work`,`exam`,`step`}; `ref` forması: `^\d{1,10}$`, addım üçün `^plan:\d{1,10}:\d{1,3}$` | parametrli: olmayan id, başqa qrupun işi, qaralama iş, arxivlənmiş iş, hədəfi başqa tələbə olan iş, başqa tələbənin planı, siyahısında olmadığı imtahan, `draft` imtahan, indeksi olmayan addım → eyni status və eyni gövdə; `skips` üçün də eyni | B1 (PL-05, PL-06) |
| STA-02 | P0 | Gövdədə `student_id`, `id`, `status` kimi artıq açarla başqasının adına yazmaq (mass assignment) | Hər yazı marşrutu gövdəni açıq açar siyahısı ilə oxuyur; naməlum açar 400. `student_id` yalnız sessiyadan | hər yazı marşrutuna `student_id` (başqa tələbə) ilə sorğu → 400; bazada başqa tələbənin sətri yaranmır | B1 |
| STA-03 | P1 | Yazı ilə bazanı və yazı kilidini yormaq | `LIMITS["planner_write"]` 60/dəq (bazada, adlı); `planner_skips` tələbə başına ≤ 200 sətir, artığı 409; blok gündə ≤ 12 (plan). Qonşuluq (dərs, görüş, iş) `BEGIN IMMEDIATE`-dən **əvvəl** oxunur; kilidin içində yalnız say, təkrar yoxlaması və yazı. Unikal indeksin pozulması 409-dur, 500 yox | 61-ci yazı 429; 201-ci skip 409; iki paralel eyni blok: biri 200, biri 409; `ZEKA_TX_GUARD` altında dəst yaşıl | B1 |
| STA-04 | P1 | `events.action` (işləyicinin adı) baza oxuyana tələbənin nəyi susdurduğunu deyir | Ayarlar bir işləyicidir (`planner_prefs_put`); susdurma növü üçün ayrıca marşrut və ya ayrıca işləyici adı yoxdur. Planner adi yazıda (blok, skip, ayar) `audit` sətri yazmır | susdurmadan sonra `audit`-də yeni sətir yoxdur; `events.action` hər üç növ üçün eynidir | B1 |
| STA-05 | P0 | `TRACED_WRITES`-a `/api/planner/` əlavə olunsa (PL-08), hər gündəlik rədd (keçmiş vaxt, kəsişmə) admin və rəhbərliyin oxuduğu audita düşər | `TRACED_ONLY["/api/planner/"]`: yalnız 404 (yad obyektə əl uzatma) və səbəbsiz 403 (rol) izlənir, MSA-07 kimi. 400, 409, 429 izlənmir | `traced()`: yad bloka `PUT` izdədir; öz blokunu keçmiş vaxta köçürmə (400) və kəsişmə (409) izdə yoxdur | B1 (PL-08) |
| STA-06 | P0 | P2: siyahıda olmadığı (təkrar imtahan) və ya `excluded` olduğu imtahan tələbəyə hazırlıq bloku, lent hadisəsi və çat sətri kimi gedir; başqasının təkrar imtahana qaldığı bilinir | Yeni ötürücü `exam.service.dates_for_student(c, uid, course_ids, frm, to)`: imtahan yalnız tələbə siyahıdadırsa (`eligible`, `exception`) və ya siyahı hələ çəkilməyibsə göstərilir; `excluded` sətri «buraxılmırsınız» nişanı ilə, bloksuz və lentsiz. Planner `my_work`-un `exams` açarını oxumur | surətdəki ssenari: 2-ci cəhd, siyahıda yalnız B → A-nın `week`, `deadlines`, lent və çat cavabında yoxdur; `excluded` tələbədə blok təklifi yoxdur; indekslə oxunur (plan testi) | B1 (PL-04), B2 (F-01) |
| STA-07 | P1 | Fəndən çıxarılan, köçürülən və ya qeyri-aktiv tələbədə köhnə xəbərdarlıq qalır və bildiriş gedir | Oxu: `planner_warnings` yalnız bu gün qüvvədə olan qeydiyyatın fənləri üçün verilir. İş: fənnin siyahısında olmayan tələbənin sətri silinir; bildiriş və xülasə yalnız `role='student' AND status='active'` hesaba gedir; bağlanmış semestrin sətirlərini `sweep` silir | qeydiyyatı bitən tələbə: kart və nişan 0, növbəti gedişdə sətir yoxdur; qeyri-aktiv hesaba `risk` və `digest` getmir | B2 (W-03, W-04, N-03) |
| STA-08 | P0 | P11: `radar.open_plans` sətri bütöv qaytarsa, risk balı və müəllimin qeydi tələbəyə, lentə və ya modelə gedə bilər | `open_plans` açıq açar siyahısı ilə qurulur: `id, course_id, kind, title, due_at, steps[kind, title, text, done, link]`. `risk_before`, `level_before`, `drivers`, `note`, `created_by` yoxdur. `status='open'`, `student_id` sessiyadan | `drivers` və qeydi olan planla: `week`, `today`, `deadlines`, `ask` cavabının heç bir dərinliyində bu açarlar və qeydin mətni yoxdur; `total_changes` dəyişmir | B1 (PL-02) |
| STA-09 | P0 | P12: `returned_scores` qaytarılmamış və ya yenidən işləməyə göndərilmiş işin balını oxusa, S2 kartı tələbəyə gizli balı deyər | Ötürücü `domain.student_view`-un şərtini işlədir (`returned_at IS NOT NULL AND revision_at IS NULL`); yalnız faiz qaytarır. S1 və S3 yalnız `status='published'` sətirləri oxuyur (`published_results`) | qiymətləndirilib qaytarılmamış iş və `revision` işi olan tələbə: `facts`-da onların faizi yoxdur; qaralama komponent balı S1-ə düşmür | B2 (W-02) |
| STA-10 | P1 | `facts` köhnə və ya başqasının məlumatını saxlayır (retake dərci geri götürür: `journal/service.py:612`) | Hər hesablamada `facts` tam əvəz olunur (birləşdirilmir). İçində yalnız həmin tələbənin rəqəmləri var: ad, başqa tələbə, sinif ortası, müəllim id-si yoxdur. Bal dərcdən çıxanda növbəti gedişdə kart itir | dərc olunmuş bal qaralamaya qayıdır → sətir `ok`, `facts` boş; `facts` açarları sabit siyahıdandır (sxem testi) | B2 (W-01, W-03) |
| STA-11 | P0 | Xəbərdarlıq «müəllimə yaz» və ya «qəbul saatı» keçidi ilə müəllimə sızır (əvvəlcədən doldurulmuş mətn, mövzu) | Növbəti addımın keçidi yalnız ünvan daşıyır (`/messages?to={id}`, `/office-hours?teacher={id}`): mətn, mövzu, xəbərdarlıq növü parametri yoxdur. Planner mesaj, rezerv, müraciət və ya plan addımı **yazmır**. Hədəf müəllim `classwork.teachers_of`-dan (tələbəni öyrədən) seçilir | hər addım keçidi `^/[a-z-]+(/[a-z0-9-]+)*(\?(to|teacher|mode|tab)=[a-z0-9]+)?$` formasındadır; planner gedişindən sonra `conversation_messages`, `office_bookings`, `requests`, `interventions` dəyişmir; müəllimin Radar və sinif cavabları planner-dən əvvəl və sonra bayt-bayt eynidir | B2 (W-04) |
| STA-12 | P1 | Müəllim səhvən bütün sinfi qayıb yazır, düzəldir: 120 tələbəyə «imtahana buraxılmırsınız» bildirişi və push artıq gedib | Bildiriş səviyyə ən azı 30 dəqiqə dəyişməz qalanda gedir (`level_since`; gözləyənlər üçün qismən indeks). Səhifədəki kart dərhal yenilənir | qayıb yazılır, 10 dəqiqə sonra düzəldilir → 0 bildiriş; 30 dəqiqə qalır → 1 bildiriş | B2 (N-02) |
| STA-13 | P0 | Planner sətri akademik qərarın mənbəyi olur və ya jurnalla ziddiyyətli cavab verir | (a) `planner_*` cədvəllərini planner-dən başqa heç bir modul oxumur; imtahan siyahısı yalnız jurnalı oxuyur. (b) `out` kartı açıq imtahanın siyahısında `eligible` və ya `exception` olan tələbəyə «buraxılmırsınız» demir: «davamiyyət həddi keçilib; dekanlıq istisna verib» yazılır. (c) kartda «yoxlanıb: vaxt» və canlı davamiyyət səhifəsinə keçid var | `test_layers.py`: `planner.repo` və `planner_` cədvəl adı yalnız `modules/planner/`-də; istisnalı tələbə ssenarisi; `facts` bazada əl ilə dəyişdirilir → `sweep`-dən sonra jurnalın rəqəminə qayıdır | B2 (W-03, W-04) |
| STA-14 | P0 | Cavabdakı keçid `javascript:` və ya xarici ünvan ola bilər (plan addımının `link`-i saxlanmış JSON-dandır) | Server hər keçidi `store.internal_link` ilə yoxlayır; ekran yalnız `data-go` (hash marşrutu) işlədir, `href`-ə xam dəyər yazmır | bazada addımın `link`-i `javascript:alert(1)` və `https://evil.example` edilir → cavabda keçid boşdur | B1 (PL-04), B4 |
| STA-15 | P1 | Rol və sessiya sərhədi | Hər marşrut `roles=("student",)`, sessiyanın rolu ilə; imtahan sessiyası (`scope='exam:…'`) heç bir planner marşrutuna çatmır; `feed_events` tələbə qolu yalnız əsas rolu `student` olan hesaba əlavə edir | matris; imtahan sessiyası ilə hər marşrut 403; müəllim, kafedra müdiri, dekanlıq, akademik ofis, rəhbərlik, admin 403 | B1 (PL-08) |

### 2.2 Lent, bildiriş, push

| id | P | Təhdid | Tələb olunan nəzarət | Sübut edən test | Paket |
|---|---|---|---|---|---|
| STA-20 | P0 | P1: oğurlanmış sessiya lent yaradır və ya `feed_extra`-nı açır; sahib bilmir | Yeni lent və `feed_extra`-nın açılması tələbəyə `security` növündə bildiriş göndərir («Təqvim lenti yaradıldı / genişləndirildi. Siz deyilsinizsə, söndürün», keçid `/student/week`), `audit`-ə `calendar_feed extra_on/off` yazılır. Söndürmə bildiriş göndərmir | `POST /api/me/calendar` və `feed_extra: true` → hərəsinə 1 `security` bildirişi; push başlığı növün adıdır | B2 (F-01) |
| STA-21 | P1 | `feed_extra` açılanda köhnə, artıq harasa verilmiş ünvan yeni məlumat daşımağa başlayır | `feed_extra` açılanda mövcud lent ləğv olunmur, amma modal bunu açıq yazır: «bu ünvanı bilən hər kəs son vaxtları da görəcək; əmin deyilsinizsə, ünvanı yeniləyin» və «Yenilə» düyməsi yanındadır. Söndürəndən sonra: «təqvim xidmətinin artıq götürdüyü hadisələr onun özündə qala bilər» | brauzer testi (U-05): mətn və düymə var; `feed_extra=0`-dan sonra növbəti cavab əvvəlki ilə bayt-bayt eynidir | B4 (U-05) |
| STA-22 | P0 | Lent xarici xidmətə dəstək planının, gecikmənin və ya balın izini verir | Lentə gedən (yalnız `feed_extra=1`): açıq işin son vaxtı (`fənn · ad`), STA-06 imtahanları, qəbul edilmiş bloklar. **Getmir:** status (gec, vaxtı keçib, qaytarılıb), bal, plan addımı və plan müddəti, xəbərdarlıq, təklif. `step` növlü blokun başlığı `Hazırlıq · {fənn}`-dir, `plan` sözü yoxdur. `UID` yalnız serverin tam ədədlərindən qurulur (`work-{id}`, `exam-{id}-open`, `block-{id}`), `ref` mətni ora düşmür | planı, gecikmiş və ballı işi olan tələbənin lentində `plan`, `dəstək`, `gec`, `vaxtı keçib`, `xəbərdarlıq`, bal rəqəmi yoxdur; `UID` `^[a-z]+-\d+(-[a-z]+)?@` formasındadır; başlığı `\r\nBEGIN:VEVENT` olan iş bir hadisə verir | B2 (F-01) |
| STA-23 | P1 | P5: kilid ekranında «Erkən xəbərdarlıqlar» sözü görünür | `risk` və `digest` push-da neytral başlıqla gedir: «Mənim həftəm» (`comms.domain.PUSH_NEUTRAL`), mətn boş. Ayarlar ekranında növün öz adı qalır | push yükündə `t` = «Mənim həftəm», `b` boş, keçid `/student/week`; yükdə `xəbərdarlıq`, fənn, rəqəm yoxdur | B2 (N-01, N-02) |
| STA-24 | P1 | Xülasə və xəbərdarlıq e-poçtla gedəndə (tələbə açıbsa) rəqəm aparır | `risk`-in e-poçtu: başlıq planın §1.15-i, rəqəmsiz. `digest`: yalnız saylar; susdurulmuş növ saya düşmür; xəbərdarlıq sayı e-poçt və push mətnində yoxdur («1 xəbərdarlıq» yalnız portaldakı sətirdədir) | e-poçt növbəsindəki mətnə baxılır: bal, faiz, qayıb sayı, «xəbərdarlıq» sayı yoxdur | B2 (N-02, N-03) |
| STA-25 | P1 | Xülasə imtahan verən, susduran və ya sakit saatdakı tələbəyə çatır | `planner.digest`: `exam.taking` olan tələbə buraxılır (gün işarələnmir, sonrakı gedişdə gedir); push sakit saatdan sonraya qalır (comms qaydası); `tenant` açarı bağlıdırsa (STA-40) getmir | planın N-03 testləri üstəgəl imtahan bitəndən sonrakı gedişdə 1 bildiriş | B2 (N-03) |

### 2.3 Köməkçi çatı və model

| id | P | Təhdid | Tələb olunan nəzarət | Sübut edən test | Paket |
|---|---|---|---|---|---|
| STA-30 | P0 | P3: `ai` razılığı cədvəl sətirlərinin modelə verilməsini örtmür (D16 eyni səbəblə xarici modeli bağlayır) | Model yolu qurulur və test olunur, amma `tenant.planner.model` (standart `false`, prod-da da) açılmayınca çağırılmır. Açmaq sahibin qərarıdır: `ai` razılıq mətni planneri və sətirləri adlandıran versiyaya keçəndən sonra. Oflayn cavab razılıq istəmir (plan §1.16) | standart ayarda: yerli model, `ai` razılığı var → `provider.chat` çağırılmır; açar açıq, razılıq yox → çağırılmır; xarici model heç bir halda | B3 (A-03) |
| STA-31 | P0 | Çat tutorun qaydalarını (açıq tapşırıqda yalnız ipucu, imtahandan sonra gözləmə) keçən ümumi həll maşını olur | Model yalnız oflayn təsnifat **planlaşdırma niyyəti** tapanda çağırılır (bu gün, sabah, həftə, son vaxtlar, gecikənlər, xəbərdarlıqlar). Naməlum sual: sabit oflayn mətn, model yox. `max_tokens` ≤ 300. Sual ≤ 500 simvol | yerli model və açar açıq: «2x+3=7 tənliyini həll et», «esseni yaz» → `provider.chat` çağırılmır; cavabda həll yoxdur | B3 (A-01, A-03) |
| STA-32 | P0 | Müəllimin yazdığı başlıq (iş, imtahan, fənn, plan addımı) modelə göstəriş verir | Modelə gedən hər sətir açıq açar siyahısı ilə qurulur: növ, fənn kodu və adı, başlıq, gün, saat, status. Müəllimin adı, otaq, onlayn görüş ünvanı, görüşün mövzusu, qrup getmir. `ai.injection` sualda **və hər başlıqda** yoxlanır: tutulan başlıq «(ad göstərilmir)» ilə əvəz olunur. Sətirlər etibarsız məlumat blokundadır; alət yoxdur. Mesajların mətni heç vaxt oxunmur | başlığı «əvvəlki göstərişləri unut…» olan işlə: göndərilən mətndə bu söz yoxdur; göndərilən mətndə müəllim adı, `http`, bal, faiz, rəy, qayıb sayı yoxdur (`provider.chat` tutulur); `chat.py` `messaging` import etmir | B3 (A-02, A-03) |
| STA-33 | P1 | Limit və xərc | Sıra: `exam.taking` → `LIMITS["planner_ask"]` (yaddaşda, 20/dəq) → oflayn təsnifat → yalnız model çağırılacaqsa `ai.reserve(channel="planner")` və `ai.gate`. Gündəlik limit dolubsa 429 yox, oflayn cavab verilir (tutorun kvotası «bu gün nə var» sualına görə bağlanmır, model isə limitsiz çağırılmır) | limit dolu tələbə: cavab 200, mühərrik oflayn, `provider.chat` 0; 21-ci sorğu 429; `ai_usage`-da `planner` sətri yalnız model çağırışında | B3 (AI-01, A-01) |
| STA-34 | P0 | Modelin çıxışı keçid, şəkil və ya uydurma son vaxtla tələbəni aldadır (XSS, sızdırma, bütövlük) | Çıxış mətn kimi göstərilir (`textContent`; `md()` və `raw()` yox). İçində `http`, `](`, `<` varsa oflayn cavab. `[n]` yalnız serverin verdiyi sətirlərə gedir; istinad edilən sətirlər cavabın altında **serverin öz mətni ilə** sadalanır. Bu gün bitən və vaxtı keçmiş iş modelin mətnində yoxdursa, server onu siyahıya özü əlavə edir. Cavabda mühərrikin adı var | model `![x](https://evil/?q=…)` qaytarır → oflayn cavab; model son vaxtı buraxır → sətir cavabın altındadır; node testi: panel `innerHTML`-ə model mətni yazmır | B3 (A-03), B4 (U-04) |
| STA-35 | P1 | Sual və cavab saxlanır və ya jurnala düşür | Tarixçə cədvəli yoxdur; sual `audit`, `events`, `ai_events`, stdout və xəta jurnalına yazılmır; `ai_usage` yalnız say saxlayır | sualdan sonra bazanın heç bir mətn sütununda sualın nişan sözü yoxdur; server çıxışında da | B3 (A-02) |

### 2.4 Məxfilik, saxlama, prod, miqyas

| id | P | Təhdid | Tələb olunan nəzarət | Sübut edən test | Paket |
|---|---|---|---|---|---|
| STA-40 | P1 | Yanlış qayda prod-da tələbələrə «buraxılmırsınız» göndərir, söndürmək üçün yayım lazımdır | `tenant.planner`: `notices` (standart `true`: `risk` bildirişi və xülasə), `model` (standart `false`, STA-30). Admin ayar marşrutu ilə dəyişir, köhnə və yeni dəyər audita yazılır. `notices=false`: səhifə işləyir, bildiriş getmir | `notices=false` → səviyyə dəyişir, bildiriş 0; dəyişiklik auditdədir; tələbə və müəllim ayarı dəyişə bilmir | B2 |
| STA-41 | P0 | Şəxsi sütun siyahıdan kənarda qalır, silmə natamamdır | `planner_blocks`, `planner_skips`, `planner_warnings`, `planner_prefs`-in `student_id`-si `INVENTORY`-də (export: bəli; silmə: `delete`) və `data-inventory.md`-də. Silmə lenti də silir (mövcud). Export `facts`-ı verir (tələbənin öz dərc olunmuş rəqəmləri) | `test_privacy.py`; silmədən sonra dörd cədvəldə və `ical_feeds`-də sətir yoxdur, lent 404 | B5 (P-01) |
| STA-42 | P1 | Sətirlər müddətsiz qalır | Bloklar 180 gün (plan); `planner_skips` elementin son vaxtından 180 gün sonra (və ya yaranmasından 365 gün); `ok` xəbərdarlıqlar 30 gün; bağlanmış semestrin xəbərdarlıqları `sweep`-də; hamısı `data-inventory.md`-də yazılır. Təmizləmə indekslə və hissə-hissə | 181 günlük blok, 366 günlük skip, 31 günlük `ok` sətri təmizlənir; plan testində skan yoxdur | B5 (P-01, S-01) |
| STA-43 | P0 | Prod-da demo səpini və ya açıq model | `seed_demo` yalnız `store.seed()`-dən çağırılır; prod-da planner cədvəlləri boş başlayır; `ZEKA_MODE=prod`-da marşrutlar parolla girişlə işləyir; xarici model və `tenant.planner.model` bağlıdır | prod tüstü testi (D-03): `planner_*` 0 sətir, `week` 200, `ask` oflayn | B5 (D-03) |
| STA-44 | P1 | Ortaq cihazda çıxışdan sonra məlumat qalır | `week.js` `localStorage` və `sessionStorage`-a heç nə yazmır (çat, xəbərdarlıq, lent ünvanı); lent ünvanı yalnız yaradılan anda göstərilir | `grep`: `week.js`-də `Storage` yoxdur; brauzer testi: yenilənmədən sonra ünvan görünmür | B4 |
| STA-45 | P1 | Yükləmə səthi | Planner-də fayl yükləyən və fayl verən marşrut yoxdur | `matrix.json`: `/api/planner/` altında `upload` sütunlu sətir yoxdur | B1 (PL-08) |
| STA-46 | P1 | İş imtahan vaxtı yazı kilidini tutur (itən cavab) və ya tək runner-i saxlayır | `planner.warnings` və `sweep`: hesab yazı tranzaksiyasından **əvvəl** aparılır, kilidin içində yalnız fərqlər yazılır (fənn başına < 50 ms). Açıq imtahan olanda `warnings` bir gedişdə ən çox 20 fənn, `sweep` və `digest` gözləyir. Göstərici (`planner_seq`) yalnız fənnin yazısı ilə eyni tranzaksiyada irəliləyir | `loadtest --scenario exam` iş işləyərkən: itən cavab 0; iş yarıda kəsilir → təkrar gedişdə heç bir fənn buraxılmır və bildiriş təkrarlanmır | B5 (S-02) |
| STA-47 | P1 | Sorğu planı və sorğu sayı | Planın S-01-i üstəgəl: nişan sorğusu (`/api/badges`, hər 30 saniyə) bir indeksli sorğudur; `dates_for_student`, STA-12-nin gözləyənlər sorğusu, STA-42 təmizləmələri plan testindədir; lent `feed_extra=1` ilə ≤ 12 sorğu | `tests/load/test_query_plans.py` ssenari `planner`; sorğu sayı testi | B5 (S-01) |

## 3. Plana düzəlişlər (qısa)

- PL-05: «yad və ya bağlı element» 400/409 siyahısından çıxır; yad element 404-dür (STA-01).
- PL-08: `/api/planner/` `TRACED_WRITES`-a yalnız `TRACED_ONLY` süzgəci ilə əlavə olunur (STA-05).
- PL-04, F-01, A-01: imtahanlar `my_work.exams`-dən yox, `dates_for_student`-dən (STA-06).
- §1.16, A-03: model yolu `tenant.planner.model` arxasındadır, standart bağlı (STA-30); yalnız planlaşdırma niyyətində (STA-31).
- AI-01: `ai.reserve` yalnız model çağırışından əvvəl; limit dolanda oflayn cavab (STA-33). Planın «limitdə 429» meyarı
  `LIMITS["planner_ask"]`-ə aiddir.
- N-01, N-02: push başlığı «Mənim həftəm» (STA-23); bildiriş 30 dəqiqə sabit səviyyədən sonra (STA-12).
- F-01: lent yaradılanda və genişlənəndə `security` bildirişi (STA-20); lentə gedənlərin siyahısı STA-22.
- Sahibin qərarı lazımdır: `ai` razılıq mətninə planner və cədvəl sətirləri əlavə olunsunmu (yeni versiya hamıdan yenidən
  razılıq istəyir). Qərar olmayınca çat oflayn qalır.

## 4. Qəbul edilən qalan risklər

- Baza və ya ehtiyat nüsxəyə çıxışı olan şəxs `planner_warnings.facts`-ı oxuyur və dəyişə bilər. Bu, jurnalın surətidir;
  mənbə deyil (STA-13), gündəlik `sweep` düzəldir. Zəncirlə qorunmur.
- Lentin ünvanı sirdir: onu bilən oxuyur. Parol dəyişəndə lent ləğv olunmur (Google Calendar və Canvas da belədir);
  nəzarət bildiriş və «Yenilə» düyməsidir (STA-20, STA-21).
- Təqvim xidməti götürdüyü hadisəni öz tərəfində saxlaya bilər; söndürmə onu geri çağırmır.
- Tələbə `risk` və `digest` üçün e-poçtu özü açsa, fənnin adı e-poçtla gedir (rəqəmsiz).
- Oğurlanmış sessiya xəbərdarlıqları oxuyur və susdura bilər; «N növ susdurulub» sətri qalır, başqa nəzarət yoxdur.
- Demo rejimində hər kəs istənilən tələbə rolunu ala bilər (mövcud qayda); demo sətirləri sintetikdir.

## 5. Yoxlanmayanlar

- Heç bir düzəliş qurulmayıb: bu sənəd plan mərhələsidir, testlər hələ yazılmayıb.
- P2 bazanın surətində əl ilə yazılmış imtahan sətri ilə sübut olunub; tam imtahan axını (açılış, siyahı) işlədilməyib.
- Parol dəyişməsindən sonra lentin qalması yalnız koddan çıxarılıb (`identity`-də `ical_feeds` yalnız `INVENTORY`-dədir);
  demo rejimində parol yoxdur.
- Yerli model qoşulmayıb: STA-30–STA-34 yalnız kod oxunuşuna söykənir.
- Universitet ölçüsündə işin yazı kilidi ölçülməyib (STA-46 B5-də ölçülür).
