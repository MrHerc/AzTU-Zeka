# Birləşdirilmiş portalın yekun qəbulu

Tarix: 2026-12-21. Budaq: `claude/tender-meitner-avsvvh-merge`. Commit: `25b93cd` (bu sənəddən əvvəlki HEAD). Baza: `810d54e`.

## Nə birləşib
- Syllabus, integrity və classroom proqramları, üstəlik proqramlararası MRG-SEC-1..8.
- Yaradılmış fayllar (locale, i18n/source) bizim tərəfi götürdü, sonra `extract` və `build` işlədi.
- CR-ACC-2 bağlandı: classwork-un bütün 156 mesajı en və ru kataloqunda var, statik test bunu yoxlayır.

## Qapılar
- Tam test (1f0a08c): `2 failed, 3412 passed, 5 skipped, 4 warnings in 2035.90s`. İki xəta 8dbe096-da düzəldildi, iki fayl: `68 passed in 16.44s`.
- Tam test (düzəlişlərdən sonra): `3418 passed, 5 skipped, 4 warnings, 5 errors in 1959.15s`. 5 xəta `tests/integration/test_import.py`-də qurulum xətasıdır (ZEKA_TX_GUARD, `/api/admin/activation-codes` 212 ms > 200 ms, tam suitin yükü altında). Tək işlədikdə keçir.
- Bu gün HEAD-də hədəfli test: `test_merge_scores`, `test_merge_fixes_pages`, `test_classwork_typed`, `test_import`: `48 passed in 20.53s`.
- `ruff check .`: All checks passed.
- `mypy`: Success, no issues found in 160 source files.
- `node --check` (frontend/js/*.js və sw.js): təmiz.
- i18n stats: ui 3552/3552, server 1790/1790, content 1520/1520, hər dildə 100%.
- Authz matrisi: dəyişməyib (416 marşrut, fərq yoxdur).
- `git status`: təmiz. HEAD uzaq budaqla eynidir.

## Nə yoxlandı
- Təhlükəsizlik yoxlaması və brauzerdə qəbul (port 5940, az/en/ru, 1440 və 390 px). Cəmi 11 tapıntı, hamısı real idi.
- Hər düzəliş öz testi ilə yenidən yoxlandı.

## Tapıntılar
| Kod | Növ | Nəticə |
|---|---|---|
| SEC-MRG-A | təhlükəsizlik (qaytarılmamış bal tələbəyə çıxırdı) | düzəldildi, test: `test_publishing_the_journal_never_shows_a_work_not_returned` |
| SEC-MRG-B | təhlükəsizlik (qaytarma ilə MRG-SEC-3 yan keçilirdi) | düzəldildi, `reason_required`, test var |
| SEC-MRG-C | funksional (dərc olunmuş bal silinirdi) | düzəldildi, eyni testdə |
| SEC-MRG-D | təhlükəsizlik (başqa tələbəyə köçürülmüş iş yoxlamada görünmürdü) | düzəldildi, test var |
| F1 | funksional (müəllim qiymət verə bilmirdi, səbəb sahəsi yox idi) | düzəldildi, səbəb dialoqu açılır, brauzer testi |
| F2 | kosmetik (bildiriş 390 px-də yana sürüşür) | düzəldildi |
| F3 | kosmetik (bilik bazası cədvəli yana sürüşür) | düzəldildi |
| F4 | kosmetik (ön şərt adları en/ru-da az) | düzəldildi |
| F5 | kosmetik (bildiriş mətnində kurs adı) | başqa yolla düzəldildi: CR-ACC-1 qərarı ilə toqquşmamaq üçün son tarix bildirişləri kursun kodunu yazır |
| F6 | kosmetik (parol dialoqunda Enter) | düzəldildi |
| F7 | kosmetik (native confirm) | düzəldildi, `confirmBox` |

Açıq qalan tapıntı yoxdur.

## Yoxlanmayan və qalan risk
- Düzəlişlərdən sonra tam suit yenidən bütöv təmiz keçmədi: 5 qurulum xətası var. Səbəb yükdür, kod deyil, amma tam suitdə təmiz yaşıl nəticə yoxdur.
- Bu gün brauzer qəbulu yenidən tam keçirilmədi. Düzəlişə toxunan hallar öz brauzer testləri ilə yoxlandı.
- ZEKA_TX_GUARD 200 ms həddi yüklü maşında `activation-codes` üçün həssasdır. Real yükdə yazma kilidi uzun tutula bilər.
- Release (Task 44) sahibin girişlərini gözləyir. Checkpoint F qapısı keçilməyib.
- Real LLM, real SMTP və real universitet məlumatı ilə yoxlama olmayıb.
