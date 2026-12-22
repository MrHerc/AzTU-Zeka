# Tələbə köməkçisi (Task 54): B5-in qəbul qeydi

Tarix: 2026-12-22. Budaq `claude/tender-meitner-avsvvh-student`, müqayisə bazası `origin/main` = `33e2de4`. Bu qeydi proqramı
quran tərəf yazıb. Müstəqil rəy (`docs/plans/student/final-plan.md` §5-in təhlükəsizlik yoxlaması) hələ aparılmayıb.

## Hökm: B1–B5 qurulub, bilinən açıq qüsur yoxdur

## 1. Qapılar

| Əmr | Nəticə |
|---|---|
| `ruff check .` | All checks passed! |
| `mypy` | Success: no issues found in 179 source files |
| `node --check frontend/js/*.js` | 0 xəta |
| `python tools/i18n.py extract`, `build`, `stats` | en və ru: ui 3937/3937, server 2021/2021, content 1520/1520 (100 %), problem 0 |
| `python tools/i18n.py lint` | 63 tapıntı (hədd 72) |
| `python tests/security/test_authz_matrix.py` | 462 marşrut, `matrix.json` dəyişmədi |
| `python tools/queryplan.py --dataset university` | 1 000 sətirdən böyük cədvəldə tam skan yoxdur (`docs/perf/planner.md` §1) |
| Yük: `exam`, `read` | itən cavab 0; baza ilə müqayisədə yavaşlama yoxdur (`docs/perf/planner.md` §3, §4) |
| A11y və brauzer testləri (`test_a11y.py`, `test_week_page.py`) | 82 və 25 test keçdi. İlk qaçışda `student-week-move` düşdü: sınaq demo-nun öz blokunu götürürdü, o isə gecikmiş işindir və hər günə sığır. Sınaq indi öz blokunu götürür, gözlədiyi rədd dəyişmədi |
| Tam dəst | GitHub Actions «CI» push olunan commit üzərində (Python 3.10–3.14 və Windows). Nəticə commit-in yoxlamalarındadır. |

## 2. Brauzer gedişi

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

## 3. Prod tüstü testi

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

## 4. Təhlükəsizlik düzəlişləri

`security-amendments.md`-də 35 düzəliş var: STA-01…15, 20…25, 30…35, 40…47. Hamısının testi var.

B5-in sahibi olduğu düzəlişlər:

| Düzəliş | Sübut |
|---|---|
| STA-41 (siyahı, ixrac, silmə, lent) | `tests/integration/test_privacy.py`: dörd cədvəl ixracdadır, silmədən sonra tələbənin sətri qalmır, lent 404 verir |
| STA-42 (saxlama) | eyni fayl: bloklar 180 gün, «Lazım deyil» yaranandan 365 gün, bağlanmış xəbərdarlıq 30 gün. Sənədin rəqəmləri kodla müqayisə olunur (`test_planner_demo.py`) |
| STA-43 (prod) | `tests/integration/test_planner_demo.py`, §3 |
| STA-46 (kilid) | `test_planner_warnings.py`: yarıda kəsilən iş heç bir fənni buraxmır və bildirişi təkrarlamır; ölçü `docs/perf/planner.md` §2, §3 |
| STA-47 (sorğular) | `tests/load/test_query_plans.py`; `test_planner_warnings.py`: lent ən çox 12 ifadə |

Qalanların testi öz id-si ilə anılır. STA-25-in testi id-siz yazılıb:
`test_the_digest_waits_for_a_student_sitting_an_exam`.

B5-də əlavə bir yarış tapıldı və bağlandı: eyni anda saxlanan iki ayar bir-birini silirdi. `put_prefs` indi sətri yazı
kilidinin altında oxuyur (`tests/security/test_planner_security.py`, `at_once`).

## 5. Bilinən məhdudiyyətlər

- Köməkçinin cavabında fənnin adı yazıldığı kimidir, tərcümə olunmur (yazılmış mətnin ümumi qaydası, `Lit`). Demo-nun en və
  ru görünüşündə həftə səhifəsi seed olunmuş fənn adını tərcümə edir, köməkçi etmir. Universitetin öz fənn adlarında fərq yoxdur.
- Davamiyyət və bal xəbərdarlığı jurnaldan 10 dəqiqəyədək gecikir. Qayıb və qiymət səhifələri canlıdır.
- Semestrin ilk həftələrində keçirilən dərslər azdır: demo tələbəsi `s109` həddi hələ keçmir.
- `planner.sweep` 10 000 tələbəli fəndə yazı kilidini 334 ms saxlayır. Belə fənn yalnız sınaq datasetindədir.

## 6. Yoxlanmayanlar və qalan risk

- Müstəqil rəy və təkzib yoxlaması.
- `main` və `content` proqramı ilə birləşmə: ortaq fayllar var (`docs/handover.md`).
- Yerli model: qoşulmayıb. Model yolu yalnız saxta modellə test olunub.
- Real push xidməti və real SMTP.
- Safari, Firefox və real telefon.
- «Keçid üçün imtahandan N bal lazımdır» mətni (S3) sahibin təsdiqini gözləyir.
- Zəhmət saatı qaydası (hər 5 bal üçün 1 saat) təxminidir. Pilotda qəbul edilən blokların payı ilə yoxlanmalıdır.
