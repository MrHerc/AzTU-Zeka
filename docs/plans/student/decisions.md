# Task 54: tələbə köməkçisi. Qərarlar və axın

Baza `386cdf0`. Modul `backend/zeka/modules/planner/`, miqrasiya `0540_planner.sql`, səhifə `#/student/week` («Mənim həftəm»).

## 1. Prinsiplər

- Yeni akademik məlumat yaranmır. Planner başqa modulların sətirlərini oxuyur.
- Xəbərdarlıqda bal və ehtimal yoxdur: qayda, rəqəmlər və bir addım (Course Signals dərsi).
- Yalnız tələbə görür. Müəllim, dekanlıq, rəhbərlik və admin üçün marşrut yoxdur.
- Qərarı tələbə verir: blok yalnız təklifdir (self-regulated learning).

## 2. Qərarlar

| № | Sual | Qərar | Səbəb |
|---|---|---|---|
| D1 | Radar balı istifadə olunsun? | Yox. Radardan yalnız tələbənin açıq dəstək planı oxunur, sorğuda analiz hesablanmır | Mövcud qayda: tələbə risk balı görmür; tutor siqnalları tələbəyə qarşı işlənmir |
| D2 | Xəbərdarlıq növləri | `attendance`, `work` (vaxtı keçmiş iş), `score` (zəif və ya düşən nəticə) | EAB və GPS Advising: dərs, tapşırıq, qiymət əsas erkən siqnallardır |
| D3 | Davamiyyət həddi | Jurnalın `standing` qaydası: `not_admitted`; ≤2 dərs ehtiyat qalıb və ya status `warning` | İmtahana buraxılışla eyni hesab, iki fərqli cavab olmur |
| D4 | «Zəif nəticə» | Dərc olunmuş komponent balı keçid payından aşağı (100-dən 51), və ya son qaytarılmış iş əvvəlki ≥2 işin ortasından 20 faiz bəndi aşağı | 51 ümumi keçid balıdır; iki nöqtədən trend çıxmır |
| D5 | Nə vaxt hesablanır | `planner.warnings` işi, 30 dəqiqədə bir, fənn-fənn, hər fəndən sonra commit | GPS Advising paket hesablayır; səhifə sabit sorğu ilə qalır; bildiriş bir dəfə gedir |
| D6 | Bildiriş | Yalnız `attendance` (yeni və ya ağırlaşan səviyyə). `work` və `score` yalnız səhifədə | İşin vaxtını `classwork.remind` bildirir. Dərc olunan balı jurnal bildirir (`grade`, hər dərcdə fənn üzrə bir dəfə; 2026-12-22-dən, DAY-5) |
| D7 | Susdurma | Hər növ ayrıca; kart və bildiriş gizlənir, «N növ susdurulub» sətri qalır | Sahibin tələbi; tələbə nəyi gizlətdiyini bilməlidir |
| D8 | İşin zəhmət həcmi | Tapşırıq: `ceil(max_bal/5)` saat, 1–6. İmtahan: fənnin krediti, 3–8 saat. Plan addımı (`read`, `practice`): 1 saat | Bazada saat təxmini yoxdur; qayda sadədir və səhifədə yazılır |
| D9 | Kreditin rolu | Eyni son vaxtda çox kreditli fənn əvvəl; imtahan saatı kreditdən | ECTS: kredit iş yükünün ölçüsüdür |
| D10 | Blok ölçüsü | 60 dəq; bir iş üçün gündə 1 blok (son 2 gündə 2) | Paylanmış təkrar tədqiqatları (spacing) |
| D11 | Boş vaxt | Standart B.e.–Şənbə 09:00–21:00, gündə ≤3 blok, dərs və görüş ətrafında 15 dəq. Tələbə dəyişir | İstirahət günü və həddi tələbə seçir |
| D12 | Təkliflər saxlanır? | Yox, GET-də determinik hesablanır. Yalnız qəbul, köçürmə, silmə yazılır | «GET yazmır»; köhnə təklif qalmır |
| D13 | iCal | Mövcud lent (`/api/me/calendar`, hash-lanmış, ləğv olunan token) genişlənir. Son vaxtlar, imtahan pəncərələri, qəbul edilmiş bloklar `feed_extra` ilə, standart **bağlı** | İkinci token lazım deyil; xarici təqvimə yeni məlumat yalnız açıq razılıqla (privacy by default) |
| D14 | Səhər xülasəsi | Opt-in, 08:00-dan, gündə bir, yalnız saylar; boş gündə getmir; sakit saatlara comms baxır | Pounce tipli dürtmə könüllü və qısa olmalıdır |
| D15 | Köməkçi çatı | Əvvəl oflayn qaydalar. Tarixçə saxlanmır | Az məlumat, az risk; cavab sətirlərdən yenidən qurulur |
| D16 | LLM | Yalnız yerli model (`cfg.local`) və `ai.gate` icazə verəndə. Xarici modelə tələbənin sətirləri getmir | `external_ai` razılıq mətni yalnız sualları əhatə edir, cədvəli yox (998-IIIQ: razılıq konkretdir) |
| D17 | Testlər (quiz) | Həll edilməmiş qiymətli test «Müddətsiz» siyahısındadır, blok almır | `quizzes` cədvəlində son vaxt yoxdur |
| D18 | Görünməyən imtahan | Yalnız tələbənin onsuz da gördüyü imtahanlar (`open`, `closed`, `released`) | Qaralama sızmamalıdır |
| D19 | Şəxsi tapşırıq əlavə etmək | Bu mərhələdə yoxdur | Tələb real sətirlərdir; Canvas/To Do əvəzi ayrıca məhsuldur |
| D20 | Saxlama | Bloklar 180 gün (`retention.purge`); həll olunan xəbərdarlıq silinir; ayar tələbə silinənədək | Minimallaşdırma |
| D21 | Menyu | NAV «Əsas» qrupunda «Mənim həftəm»; BOTTOM-da «Cədvəl» yerinə «Həftəm». Cədvələ həftə səhifəsindən keçid | 390 px-də 4 yer var; həftə cədvəli özündə saxlayır |
| D22 | Əsas səhifə | «Bu gün» kartı köhnə bugünkü dərslər kartını əvəz edir | Eyni dərs iki dəfə görünmür |

## 3. Aktorlar və hüquqlar

| Aktor | Edə bilər | Edə bilməz |
|---|---|---|
| Tələbə (sessiya rolu `student`) | Öz həftəsi, siyahısı, xəbərdarlıqları, blokları, ayarları, lenti, çat | Başqasının heç nəyini. Yad id mövcud olmayan id ilə eyni 404 |
| Müəllim | Heç nə yeni. Radar ekranı dəyişmir | Planı, bloku, susdurmanı, planner xəbərdarlığını görmək |
| Dekanlıq, rəhbərlik, admin | Heç nə | Eyni |
| Təqvim proqramı (token) | Lenti oxumaq | Bal, rəy, xəbərdarlıq (lentdə yoxdur) |
| Job runner | Xəbərdarlıq, xülasə, təmizləmə | Akademik cədvəllərə yazmaq |

Bütün marşrutlar `roles=("student",)`. `student_id` yalnız sessiyadan gəlir, sorğudan yox.

## 4. Verilənlər (0540)

- `planner_blocks(id, student_id, day, start, end, kind, ref, status 'accepted'|'dropped', created_at, updated_at)`. İndeks `(student_id, day)`, `(day)`.
- `planner_warnings(student_id, course_id, kind, ref, level, facts JSON, first_at, updated_at, notified_level)`. PK ilk dörd sütun. Mətn saxlanmır: oxuyanda üç dildə qurulur.
- `planner_prefs(student_id PK, digest 0|1, digest_day, data JSON: mute, from, to, days, daily_max, feed_extra)`. Qismən indeks `digest=1`.

Hər üç cədvəl `INVENTORY`-də (export və sil) və `data-inventory.md`-dədir.

## 5. Axın

### 5.1 Oxuma

- `GET /api/planner/week?offset=` (−1..+4): dərslər (`timetable.week_of`), son vaxtlar, imtahan pəncərələri, qəbul görüşləri, plan addımları, bloklar, təkliflər, «sığmayan saatlar».
- `GET /api/planner/today`: əsas səhifə kartı. Bugünkü dərs, son vaxt (48 saat), növbəti blok, ən ağır 3 xəbərdarlıq.
- `GET /api/planner/deadlines`: vahid siyahı. Status: başlanmayıb, təqdim olunub, gec təqdim olunub, qaytarılıb, yenidən işləməyə, vaxtı keçib. Mənbə `classwork.my_work`; bal və rəy cavaba köçürülmür.
- `GET /api/planner/warnings`: xəbərdarlıqlar və «yoxlanıb: vaxt».

Heç bir GET yazmır. `r_radar.iv_out` çağırılmır, çünki o, plan addımlarını GET-də yeniləyir.

### 5.2 Təklif qaydası (`planner/domain.py`, I/O yoxdur)

1. Elementlər: 14 gün ərzindəki açıq tapşırıqlar (`late_rule=mark` olan gecikmiş iş 14 günədək), imtahanlar, plan addımları.
2. Tələb = D8 saatı − qəbul edilmiş blok − silinmiş blok.
3. Sıra: gecikmiş, sonra son vaxt, sonra kredit (çoxdan aza), sonra növ və id.
4. Hər saat ən erkən boş yerə qoyulur: son vaxtdan əvvəl, indidən sonra (30 dəqiqəyə yuvarlanır), D10 və D11 hədləri ilə. Gecikmiş iş ən yaxın boş yerə.
5. Yer yoxdursa «N saat sığmadı» yazılır.

Hər təklifdə səbəb var: «son vaxt cümə 23:59; 10 ballıq iş ≈ 2 saat».

### 5.3 Blokun vəziyyətləri

`təklif` (saxlanmır) → `accepted` | `dropped`.

| Keçid | Əməl | Yoxlama |
|---|---|---|
| təklif → accepted (eyni və ya yeni vaxt) | `POST /api/planner/blocks` | element tələbəyə aiddir və açıqdır; keçmiş deyil; son vaxtdan əvvəl (gecikmiş istisna); dərs, görüş, başqa blokla kəsişmir; 60 dəq; horizont 14 gün |
| accepted → başqa vaxt | `PUT /api/planner/blocks/{id}` | eyni |
| təklif → dropped | `POST /api/planner/blocks` (`status=dropped`) | element tələbəyə aiddir |
| accepted / dropped → silinir | `DELETE /api/planner/blocks/{id}` | sahiblik; təklif yenidən çıxa bilər |

Yazı `BEGIN IMMEDIATE` ilə, eyni açar təkrarı yeni sətir yaratmır. Gündə 12 blokdan çox olmur. Təqdim olunan işin bloku «tamam» görünür (oxuyanda hesablanır). Cədvəl dəyişib blokla kəsişirsə «toqquşur» işarəsi çıxır, blok avtomatik köçmür.

### 5.4 Xəbərdarlığın vəziyyətləri

`yoxdur` → `diqqət` → `kritik` → `buraxılmır` (yalnız davamiyyət) → silinir (şərt aradan qalxanda).

`planner.warnings` cari semestrin hər fənnini gəzir: `journal.course_standing`, dərc olunmuş ballar, vaxtı keçmiş və qaytarılmış işlər. Yalnız dəyişən sətir yazılır. `incomplete` statusunda davamiyyət xəbərdarlığı verilmir. Açıq imtahan olanda iş gözləyir.

| Vəziyyət | İzah nümunəsi | Bir növbəti addım |
|---|---|---|
| attendance diqqət/kritik | «18 saatdan 4 saat üzrsüz qayıb; hədd 25%. Daha 0 dərs buraxa bilərsiniz; növbəti qayıbda imtahana buraxılmayacaqsınız.» | Müəllimə yaz (`/messages?to=`) |
| buraxılmır | hədd keçilib, rəqəmlərlə | Üzrlü qayıb müraciəti (növ bağlıdırsa müəllimə yaz) |
| work | «X işinin vaxtı N gün əvvəl bitib» | `late_rule=mark`: işi aç; `refuse`: müəllimə yaz |
| score | «Aralıq: 30-dan 12 (keçid payı 51%)» | Açıq Radar planı varsa onu aç; yoxdursa qəbul saatı (müəllimin saatı varsa); yoxdursa tutor, `socratic` |

Açıq tapşırıq zamanı tutorun «yalnız ipucu» qaydası və imtahan bloku olduğu kimi qalır.

### 5.5 Bildirişlər

| Hadisə | Kimə | Növ | Kanal |
|---|---|---|---|
| Davamiyyət xəbərdarlığı yarandı və ya ağırlaşdı | tələbə | yeni `risk` | portal, push; e-poçt standart bağlı |
| Səhər xülasəsi (opt-in) | tələbə | yeni `digest` | portal, push; e-poçt standart bağlı |

- Push yalnız növün adını göstərir (`PUSH_TITLE`-a əlavə olunmur). Fənn, bal, qayıb sayı kilid ekranında yoxdur.
- Susdurulmuş növ bildiriş göndərmir. Eyni səviyyə təkrar bildirilmir (`notified_level`).
- Başqa heç bir bildiriş əlavə olunmur.

### 5.6 Lent

`timetable.feed_events` tələbə üçün `planner.calendar_events` əlavə edir (`feed_extra=1` olanda). Son vaxt 30 dəqiqəlik hadisədir. Çoxgünlük imtahan pəncərəsi iki hadisədir: açılır, bağlanır. Başlıqda fənn və ad var; bal yoxdur. Bağlı tokenə 404, mövcud limitlər qalır.

### 5.7 Köməkçi

`POST /api/planner/ask {question}`.

1. İmtahan verən tələbəyə rədd (`exam.taking`, tutor və mesajlaşma kimi). Yaddaş limiti `planner_ask`.
2. Oflayn niyyət (az/en/ru açar sözlər): bu gün, sabah, həftə, son vaxtlar, xəbərdarlıqlar. Başqa sualda nə soruşmaq mümkün olduğu yazılır və tutora, kampus köməkçisinə keçid verilir.
3. Cavabın hər bəndi öz sətrinə istinad edir `[n]`, keçidlə.
4. LLM yalnız D16 ilə: `ai.reserve` (ümumi gündəlik limit, kanal `planner`), `ai.sender` (maskalama), `ai.injection` olanda oflayn.
5. Modelə gedən: sual və nömrəli sətirlər (dərs, son vaxt, blok). **Getmir:** bal, rəy, faiz, xəbərdarlıq, imtahan sualı, iş mətni. Başlıqlar etibarsız məlumat blokunda verilir; alət yoxdur.
6. Çıxışda istinad yoxdursa və ya mövcud olmayan sətrə gedirsə, oflayn cavab qaytarılır. Xəbərdarlıqları server mətnin altına özü əlavə edir.

## 6. Modul sərhədləri (yoxlanmış kod)

Planner yalnız `service.py` çağırır. Lazım olan əlavələr:

- `classwork.service`: fənn üzrə vaxtı keçmiş işlər (`owing` üzərində) və qaytarılmış işlərin faizləri. `my_work`, `teachers_of`, `days_ahead` var.
- `journal.service`: `course_standing`, `term_rules` var; dərc olunmuş komponent balları üçün bir ötürücü.
- `qa.office_hours`: `mine`, `calendar_events`, `hours_of` var.
- `exam.service`: `dates_for`, `taking` var.
- `legacy/radar.py`: tələbənin açıq planlarını saxlandığı kimi oxuyan funksiya.
- `comms.domain`: `risk`, `digest` növləri; `quiet_hours` var.
- İşlər `legacy/periodic.py`-də; export və silmə `identity/repo.INVENTORY`-də.

`content` proqramı ilə ortaq fayllar: `shell.js`, `main.js`, `index.html`, `routes.py`, `periodic.py`, `matrix.json`. Dəyişikliklər kiçik və əlavə xarakterlidir.

## 7. Miqyas, UI, yoxlama

- Səhifə sorğuları tələbənin fənn sayından asılıdır (≤10), universitetin ölçüsündən yox. `week_of` fənn başına 2 sorğu edir. Yeni oxu marşrutları `tools/queryplan.py`-yə düşür; 1000+ sətirli cədvəldə tam skan olmur.
- 390 px: günlər şaquli siyahıdır. Köçürmə sürükləməsiz, «gün və saat» forması ilə (WCAG 2.5.7). Status rənglə deyil, mətnlə də.
- `SCREENS`: `/student/week`, əsas səhifə. Mətnlər `i18n/en|ru/student-*.json`.
- Demo: `store`-dan mövcud sətirlər kifayətdir; işi bir dəfə işlətmək xəbərdarlıqları doldurur.
- Testlər: `domain` (determinizm, hədlər, davamiyyət sərhədi), sahiblik və yad id, GET yazmır, susdurma, bildiriş bir dəfə, lentdə bal yoxdur, LLM-ə gedən mətndə bal yoxdur, export və silmə.

## 8. Qalan risklər

- Zəhmət saatı təxminidir. Müəllim sahəsi sonrakı mərhələ ola bilər.
- Xəbərdarlıq 30 dəqiqəyədək gecikir. Davamiyyət səhifəsi canlıdır.
- Yerli model yoxdursa çat yalnız hazır niyyətləri başa düşür.
- Xəbərdarlığın davamiyyətə təsiri ölçülməyib; pilotda yoxlanmalıdır.
