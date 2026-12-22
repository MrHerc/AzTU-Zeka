# Tələbə köməkçisi (Task 54): son qəbul

Tarix: 2026-12-22. Budaq `claude/tender-meitner-avsvvh-student`, müqayisə bazası `origin/main` = `33e2de4`. Yoxlanan kod: `aceb4aa`
və bu commit-in düzəlişləri. Birinci hissə proqramı qurmayan tərəfin son qəbuludur. İkinci hissə (B1–B7) quran tərəfin öz qeydidir.

## Hökm: KEÇDİ, «CI» bu commit-də yaşıl olanda

Açıq təhlükəsizlik və ya funksional qüsur tapılmadı. Dörd görünüş və mətn qüsuru tapıldı və düzəldildi (§6). Tam dəst GitHub
Actions «CI»-dır (12 iş); `aceb4aa`-da 12/12 yaşıl idi, bu commit-in nəticəsi onun öz yoxlamalarındadır.

| № | Bənd | Nəticə |
|---|---|---|
| 1 | İş ağacı təmiz, HEAD push olunub | KEÇDİ |
| 2 | Qapılar | KEÇDİ (§1) |
| 3 | Brauzer gedişi, 1440 və 390 px, az, en, ru | KEÇDİ (§2) |
| 4 | Prod tüstü testi | KEÇDİ (§4) |
| 5 | 35 təhlükəsizlik düzəlişinin testi | KEÇDİ (§5) |

## 1. Qapılar

| Əmr | Nəticə |
|---|---|
| `ruff check .` | All checks passed! |
| `mypy` | Success: no issues found in 179 source files |
| `node --check frontend/js/*.js` | 0 xəta |
| `python tools/i18n.py stats` | en və ru: ui 3938/3938, server 2026/2026, content 1520/1520 (100 %) |
| `python tools/i18n.py lint` | 63 tapıntı (hədd 72) |
| `python tests/security/test_authz_matrix.py` | 462 marşrut, `matrix.json` dəyişmədi |
| `python tools/queryplan.py --dataset university` | oxu marşrutlarında və planner işlərində böyük cədvəlin tam skanı yoxdur; bir skan `leader` ssenarisindədir, alət onu qəsdən yalnız göstərir. Planner: 19 marşrut, ən yavaşı `GET /ical` 24 ms |
| Planner, məxfilik, qat, matris, sorğu planı və dövri iş testləri (`aceb4aa`) | 455 keçdi |
| Düzəlişlərdən sonra: planner testləri | 375 keçdi |
| Düzəlişlərdən sonra: `test_week_page.py`, `test_a11y.py` | 107 keçdi |
| Tam dəst | GitHub Actions «CI». `7b6dd91`-də 12 işdən 10-u yaşıl idi: iki test iki oxunuş arasında saniyə dəyişəndə düşürdü (yeni STA-11 testi və köhnə `test_the_evidence_page_counts_live_and_exports`). Hər ikisi indi bir anın saatı ilə oxuyur, müqayisə dəyişmədi; saniyə qəsdən dəyişdiriləndə də keçir |

## 2. Brauzer gedişi

`git archive HEAD`, yeni `ZEKA_DATA`, port 5582, Chromium (Playwright). Altı birləşmənin hamısında eyni nəticə.

Hazırlıq: demo tələbəsi Ayselin qayıbı az idi, planı da yox idi. Kafedra müdiri interfeysin öz marşrutu ilə 8 dərsi «qayıb» yazdı,
Rauf Radar planı yaratdı. Xəbərdarlığı `planner.warnings` işi yazdı.

| Addım | Nəticə |
|---|---|
| Mənim həftəm | 15 dərs, 2 son vaxt (25 və 26 dekabr), qəbul görüşü 23 dekabr 15:40, dəstək planının 4 addımı, 2 blok, səbəbi ilə 3 təklif |
| Təklif → «Qəbul et» | blok yarandı |
| Başqa təklif → «Başqa vaxt», blok → «Köçür» | dərsin üstünə rədd: «Bu vaxt dərs və ya görüşlə kəsişir»; boş vaxta yazıldı və köçürüldü |
| Davamiyyət xəbərdarlığı | «90 saatdan 18 saat buraxılıb; hədd 25%, yəni 22 saat», «Daha 3 üzrsüz qayıb olsa…», rəqəmlərin izahı, mənbə, bir addım |
| Xəbərdarlıqdan qəbul saatı | «Müəllimə yaz» → söhbətin başındakı «Qəbula yazıl» → görüş yazıldı. Mesajlar bağlıdırsa, kartın öz addımı qəbul saatıdır (`test_a_watch_card_counts_the_absences_to_spare_and_follows_the_ladder`) |
| Təqvim lenti | 200; genişlənəndə son vaxt və blok əlavə olunur; söndürəndən sonra 404. Lentdə plan, xəbərdarlıq, gecikmə sözü yoxdur |
| «bu gün nə etməliyəm» | bu günün 3 dərsi, davamiyyət və vaxtı keçmiş iş, hər biri `[n]` keçidi ilə; «Oflayn qaydalar» |
| Növü susdurmaq | nişan 1 → 0, əsas səhifədən itir, geri açılır |
| `fidan` | yalnız öz həftəsi: öz son vaxtı, öz plan addımı, Ayselin görüşü yoxdur |
| `s030`, `s109` | «Diqqət» (10/60 və 12/60) və «Buraxılmır» (16/60), addım «Qayıbı üzrlü et» |
| Üfüqi sürüşmə, konsol xətası, 5xx | 0, 0, 0 |

## 3. Müəllim və push

- `rauf`: `/api/planner/*` marşrutlarının altısı da 403. Radar, tələbə kartı, siniflər və nişanlar əvvəlki cavabla müqayisə olundu:
  fərq yalnız yazılan qayıbların rəqəmləri, yaradılan plan və qəbul saatına yazılma bildirişidir.
- Push: xəbərdarlığın yükü `{"t": "Mənim həftəm", "b": "", "l": "/student/week"}`. Növ, fənn, rəqəm yoxdur.

## 4. Prod tüstü testi

`ZEKA_MODE=prod`, yeni `ZEKA_DATA`, dəftər açarı ayrıca, port 5583: `migrate` 0001–0542, `create-admin`, idxal, birdəfəlik kodla
aktivləşmə və parolla giriş işləyir. Planner cədvəlləri boş başlayır, sintetik istifadəçi yoxdur, demo girişi 404, sessiyasız 401.
Bütün planner səhifələri 200, «DEMO» yoxdur. Başqa tələbənin bloku olmayan blokla eyni 404-dür. Lent 200, söndürəndən sonra 404.
Üç planner işi və `retention.purge` `ok`.

## 5. Təhlükəsizlik düzəlişləri

35 id-nin (STA-01…15, 20…25, 30…35, 40…47) hamısı testdə adı ilə var və testlər keçir. Qəbulda iki boşluq bağlandı:

- STA-11-in tələb etdiyi müqayisə testi yox idi: `test_a_warning_shows_and_tells_the_teacher_nothing` əlavə olundu
  (müəllimin Radar, sinif və nişan cavabları bayt-bayt eynidir; mesaj, görüş, müraciət, plan və bildiriş yaranmır);
- STA-25-in testi id-siz idi, id yazıldı.

## 6. Qəbulda düzəldilən görünüş və mətn qüsurları

| Qüsur | Düzəliş | Test |
|---|---|---|
| Telefonda «Bu səhifədə yenisiniz?» ipucu köməkçinin sual sahəsini örtürdü | səhifə ipucunun üstünə qədər sürüşür (`m-teacher.css`) | `test_week_page.py`, 390 px |
| Sahədən çıxanda ipucu barmağın altına qayıdırdı, «Soruş» basılmırdı | forma işlənəndə ipucu gizli qalır | eyni test; köhnə CSS ilə düşür |
| «≈ 1 saat» iki sətrə bölünürdü | qırılmayan boşluq (`week.js`) | `test_week_page.py`, üç dil |
| en və ru cavabda otaq azərbaycanca qalırdı («Əsas korpus, 220»), həftədə isə tərcümə idi | otağın hissələri də tərcümə olunur (`planner/chat.py`) | `test_planner_chat.py` |

## 7. Məhdudiyyət və qalan risk

- Vahidi (qrupu) olmayan idxal cədvəlində hər sətir fənnin bütün tələbələrinə görünür və təqvim lentinə düşmür. `/api/schedule` də
  eyni cavabı verir: bu davranış proqramdan əvvəldir. Prod idxalında cədvəl sətri vahidə bağlanmalıdır.
- Davamiyyət xəbərdarlığı jurnaldan 10 dəqiqəyədək gecikir.
- Yoxlanmayıb: real push xidməti, real SMTP, qoşulmuş yerli model, Safari, Firefox, real telefon, `main` və `content` ilə birləşmə.

---

# Quran tərəfin qeydi (B5)

### B1. Qapılar

| Əmr | Nəticə |
|---|---|
| `ruff check .` | All checks passed! |
| `mypy` | Success: no issues found in 179 source files |
| `node --check frontend/js/*.js` | 0 xəta |
| `python tools/i18n.py extract`, `build`, `stats` | en və ru: ui 3938/3938, server 2026/2026, content 1520/1520 (100 %), problem 0 |
| `python tools/i18n.py lint` | 63 tapıntı (hədd 72) |
| `python tests/security/test_authz_matrix.py` | 462 marşrut, `matrix.json` dəyişmədi |
| `python tools/queryplan.py --dataset university` | 1 000 sətirdən böyük cədvəldə tam skan yoxdur (`docs/perf/planner.md` §1) |
| Yük: `exam`, `read` | itən cavab 0; baza ilə müqayisədə yavaşlama yoxdur (`docs/perf/planner.md` §3, §4) |
| A11y və brauzer testləri (`test_a11y.py`, `test_week_page.py`) | 82 və 25 test keçdi. İlk qaçışda `student-week-move` düşdü: sınaq demo-nun öz blokunu götürürdü, o isə gecikmiş işindir və hər günə sığır. Sınaq indi öz blokunu götürür, gözlədiyi rədd dəyişmədi |
| Tam dəst | GitHub Actions «CI» push olunan commit üzərində (Python 3.10–3.14 və Windows). Nəticə commit-in yoxlamalarındadır. |

### B2. Brauzer gedişi

Təzə demo (`run.py --reset`, yeni `ZEKA_DATA`, port 5583), Chromium (Playwright), 1440 və 390 px, az, en, ru: altı
birləşmə. Ssenari `docs/DEMO.md` §14-dür.

| Addım | Nəticə (altı birləşmədə eyni) |
|---|---|
| Əsas səhifə, «Bu gün» kartı | görünür |
| Aysel, həftə | 2 qəbul edilmiş blok, 1 təklif səbəbi ilə |
| Təklif → «Qəbul et» | blok yaranır, fokus «Köçür»dədir |
| Bloku son vaxtdan sonraya köçürmək | formada rədd: «Blok son vaxtdan sonra ola bilməz» (en, ru tərcüməsi ilə) |
| «Sil» | blok itir |
| Son tarixlər | 3 sətir, status sözlə |
| Xəbərdarlıqlar | vaxtı keçmiş iş, qayda, mənbə, bir addım |
| Köməkçi, «Bu gün nə etməliyəm?» | sətirlər `[n]` istinadı ilə |
| Ayarlar, «Təqvimə ixrac» | açılır |
| `s030` | RİY-1101 və QRF-1104 «Diqqət»: 60 saatdan 10 və 12 saat, hədd 15 |
| `s109` | İNG-1105 «Buraxılmır»: 60 saatdan 16 saat, hədd 15 |
| `fidan` | dəstək planının addımı həftənin yanında |
| Üfüqi sürüşmə (60 ölçü) | 0 |
| Konsol xətası, səhifə xətası, 5xx | 0 |

Susdurmaq, «Lazım deyil», «Təklifləri qaytar», lentin yaradılması, yenilənməsi və söndürülməsi, imtahan rəddi bu gedişdə
təkrarlanmayıb: onları `tests/e2e/week.js` üç dildə yoxlayır.

### B3. Prod tüstü testi

`ZEKA_MODE=prod`, təzə `ZEKA_DATA`, qiymət dəftərinin açarı data qovluğundan kənarda (0600), port 5584.

| Addım | Nəticə |
|---|---|
| `manage.py migrate` | 0001–0542 tətbiq olundu |
| `manage.py create-admin`, `import` (təşkilat, semestr, istifadəçi, fənn, vahid, qeydiyyat, cədvəl) | hamısı qəbul olundu |
| `planner_*` cədvəlləri başlanğıcda | 4 cədvəl, 0 sətir |
| `POST /api/auth/demo`, `GET /demo/login` | 404, 404 |
| Girişsiz `GET /api/planner/week` | 401 |
| Parolla tələbə girişi | 200 |
| `week`, `today`, `deadlines`, `warnings`, `prefs` | 200, cavabda «DEMO» yoxdur; həftədə idxal olunan dərslər var |
| `POST /api/planner/ask` | 200, «Oflayn qaydalar» |
| Olmayan blok: `DELETE`, `PUT` | 404, 404 |
| Bir tələbənin ayarı başqasında | görünmür |
| Dövri işlər | `planner.warnings`, `planner.sweep`, `planner.digest`: `ok` |

Qruplar və tələbənin parolu bazaya birbaşa yazıldı: qrupların idxal növü yoxdur (ekranda yaradılır), aktivləşdirmə kodu
planner-in mövzusu deyil. Cədvəl qrupsuz idxal olundu. Yerli model və məxfilik razılığı ilə eyni yoxlama
`tests/integration/test_planner_demo.py`-dədir: model qoşulu olsa da, `tenant.planner.model` bağlı ikən çağırılmır.

### B4. Təhlükəsizlik düzəlişləri

`security-amendments.md`-də 35 düzəliş var: STA-01…15, 20…25, 30…35, 40…47. Hamısının testi var.

B5-in sahibi olduğu düzəlişlər:

| Düzəliş | Sübut |
|---|---|
| STA-41 (siyahı, ixrac, silmə, lent) | `tests/integration/test_privacy.py`: dörd cədvəl ixracdadır, silmədən sonra tələbənin sətri qalmır, lent 404 verir |
| STA-42 (saxlama) | eyni fayl: bloklar 180 gün, «Lazım deyil» yaranandan 365 gün, bağlanmış xəbərdarlıq 30 gün. Sənədin rəqəmləri kodla müqayisə olunur (`test_planner_demo.py`) |
| STA-43 (prod) | `tests/integration/test_planner_demo.py`, B3 |
| STA-46 (kilid) | `test_planner_warnings.py`: yarıda kəsilən iş heç bir fənni buraxmır və bildirişi təkrarlamır; ölçü `docs/perf/planner.md` §2, §3 |
| STA-47 (sorğular) | `tests/load/test_query_plans.py`; `test_planner_warnings.py`: lent ən çox 12 ifadə |

Qalanların testi öz id-si ilə anılır.

B5-də əlavə bir yarış tapıldı və bağlandı: eyni anda saxlanan iki ayar bir-birini silirdi. `put_prefs` indi sətri yazı
kilidinin altında oxuyur (`tests/security/test_planner_security.py`, `at_once`).

### B5. Bilinən məhdudiyyətlər

- Davamiyyət və bal xəbərdarlığı jurnaldan 10 dəqiqəyədək gecikir. Qayıb və qiymət səhifələri canlıdır.
- Semestrin ilk həftələrində keçirilən dərslər azdır: demo tələbəsi `s109` həddi hələ keçmir.
- `planner.sweep` 10 000 tələbəli fəndə yazı kilidini 334 ms saxlayır. Belə fənn yalnız sınaq datasetindədir.

### B6. Yoxlanmayanlar və qalan risk

- `main` və `content` proqramı ilə birləşmə: ortaq fayllar var (`docs/handover.md`).
- Yerli model: qoşulmayıb. Model yolu yalnız saxta modellə test olunub.
- Real push xidməti və real SMTP.
- Safari, Firefox və real telefon.
- «Keçid üçün imtahandan N bal lazımdır» mətni (S3) sahibin təsdiqini gözləyir.
- Zəhmət saatı qaydası (hər 5 bal üçün 1 saat) təxminidir. Pilotda qəbul edilən blokların payı ilə yoxlanmalıdır.

### B7. Müstəqil rəyin düzəlişləri (2026-12-22)

Hər düzəlişin testi köhnə kodda düşür, yeni kodda keçir (yalnız tərcümə dəyişiklikləri istisnadır).

| Tapıntı | Düzəliş | Test |
|---|---|---|
| COR-1, COR-8, SEC-ST-1 | bağlanmış semestrin fənni, fəndən çıxmış tələbə və düzəlişi hələ oxunmamış qayıb üçün bildiriş getmir | `test_planner_warnings.py` |
| COR-2, COR-3, COR-7, WALK-STU-2 | keçmiş blok saat sayılır; `done` və `closed` ayrıdır; vaxtı keçmiş düzəliş və plan addımı blok ala bilir | `test_planner_week.py` |
| COR-4 | köçürülmüş dərs köhnə vaxtında qalmır | `test_planner_timetable.py` |
| COR-5 | açıq imtahanın bağlanma vaxtı 48 saatlıq siyahıdadır | `test_planner_week.py` |
| WALK-STU-1, 3, 5, 8, LA-4 | plan addımının başlığı, fənnin və otağın adı oxucunun dilindədir; bitmiş dərs sonda yazılır; «Gələn həftə» və «Növbəti imtahan nə vaxtdır?» sualları tanınır | `test_planner_chat.py`, `test_planner_eval.py` |
| WALK-STU-6, 7, LA-2, 9, 10, 11, 14 | ixrac pəncərəsi, «Geri», etiketlər, söz bölünməsi, `[n]` adları | `test_week_page.py` |
| LA-1, 3, 5, 6, 8, 12, 13, 15 | mətnlər və tərcümələr | `test_planner_warnings.py` (səviyyə sözləri, komponent adı) |
