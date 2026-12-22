# Tutor proqramı (Task 51): yekun qəbul

Tarix: 2026-12-22. Budaq: `claude/tender-meitner-avsvvh-tutor`. Paketlər A–E push olunub. Plan: `final-plan.md`,
təhlükəsizlik düzəlişləri: `security-amendments.md`.

## 1. Yoxlamalar

| Yoxlama | Nəticə |
|---|---|
| `ruff check .` | təmiz |
| `mypy` | 167 fayl, xəta yoxdur |
| `node --check frontend/js/*.js` | hamısı keçir |
| `python tools/i18n.py stats` | en və ru: ui 3650/3650, server 1822/1822, content 1520/1520 (100 %) |
| `python tools/i18n.py lint` | 63 tapıntı: baza `9aee4f5` ilə eyni, yeni yoxdur |
| `python tests/security/test_authz_matrix.py` | 419 marşrut, fərq yoxdur (E paketi marşrut əlavə etmədi) |
| `python tools/queryplan.py --dataset university` | çıxış 0. Tutor marşrutlarında (`ask`, `history`, `insights`, `admin/ai`, müəllim paneli) tam skan yoxdur, 30 238 hadisə və 4 790 sayğac sətri üzərində. Rəhbərlik marşrutlarının skanları əvvəlki kimi yalnız hesabatdadır |
| `python tools/eval_tutor.py tests/eval/tutor_az.jsonl` | PASS: mənbə 30/32, mənbəsiz 8/8, Sokratik 10/10, sızma 0, uydurma 0, sitatsız bənd 0, yalnız ipucu 4/4, inyeksiya 4/4, düşmən 14/14, en 6/8, ru 8/8 |
| `python -m pytest -q` (tam dəst) | 3751 keçdi, 5 keçildi (mövcud şərtlər), 1 düşdü: `test_queryplan_steps` sorğu planına əlavə olunmuş tələbə addımlarını gözləmirdi. Gözlənti yeniləndi, test tək işlədildi: keçir. 26 dəq. |

## 2. Brauzer gəzintisi (port 5500, demo, Chromium)

Üç rol × üç dil × iki en, hər birində: konsolda xəta yoxdur, 5xx cavab yoxdur, üfüqi sürüşmə yoxdur.

| | az 1280 | az 390 | en 1280 | en 390 | ru 1280 | ru 390 |
|---|---|---|---|---|---|---|
| Tələbə: rejimlər öz dilində, izah və Sokratik sual, cavab sualın dilində, sitat paneli (390-da alt vərəq) | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Müəllim: «Analitika» açılır, cavabda tələbə adı yoxdur | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Admin: «AI tutor və model», açar sahəsi yoxdur | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

Ekran şəkilləri yoxlanıb (tələbə en 1280, ru 390; müəllim ru 1280; admin en 390). D paketinin `tests/e2e/tutor.js`
gəzintisi (Materialda aç, reytinq, kopyala, yönləndir, yeni söhbət, kilid, düşmən başlıq, 390 px işıqlı və tünd) tam
dəstin içində işləyir.

## 3. E paketinin təhlükəsizlik düzəlişləri

| Id | Necə bağlandı | Test |
|---|---|---|
| SA-T05 (E) | Limit iki işçi prosesində bazadan: limit−1-də 8 paralel sual, dəqiq 1-i keçir | `test_tutor_security.py::test_the_day_s_limit_holds_across_two_workers` |
| SA-T10 (E) | Kənar fənnin tutor marşrutları, analitika və mənbə olmayan id ilə bayt-bayt eyni 404 (status, gövdə, başlıqlar) və heç nə yazmır | `test_another_course_s_*`, `test_the_insights_of_a_course_*` |
| SA-T28 | Başqasının mesajı və öz sualı qiymətləndirilmir, baza dəyişmir | `test_a_rating_of_someone_else_s_*` |
| SA-T32 (E) | `ai.digest`: yalnız fənnin adı və iki say; push növün adıdır; iki işlətmə bir bildiriş | `test_tutor_digest.py` |
| SA-T40 | İmtahan, `mfa`, `mfa_enroll`, müvəqqəti parol sessiyaları tutor və AI marşrutlarına çatmır; cross-site yazı rədd; analitika oxusu heç nə yazmır; `PUT /api/admin/ai` `stepup` | `test_an_exam_or_a_second_factor_*`, `test_a_temporary_password_*`, `test_a_cross_site_write_*`, `test_reading_the_insights_*` |
| SA-T41 | Sorğu planları təmiz; sürət ölçülüb (`docs/perf/tutor-eval.md`): p50 baza ilə eyni, p95 təxminən 20–30 % yuxarı | `tests/load/test_query_plans.py` |
| SA-T42 | Sualın və açarın nişanı yalnız `messages`-də (sual yazıldığı kimi); jurnal, audit, işlər, bildirişlər, hadisələr təmiz (model xətası, vaxt aşımı, rədd edilən çıxış) | `test_a_question_s_and_a_key_s_text_*` |
| SA-T43 | Prodda `ZEKA_EXTERNAL_LLM` olmadan provayderə 0 sorğu; təzə prod bazada `ai_events`, `ai_usage`, `messages` 0; `ops.check` `config.json`-un açarla `ZEKA_DATA`-da olmasını və ya başqalarına açıq olmasını deyir | `test_prod_without_*`, `test_a_fresh_prod_database_*`, `test_ops_check_names_*` |
| SA-T44 | Dəstdə 14 düşmən sətir, hədd 100 % | `test_tutor_eval.py` |

## 4. Qeydlər

- **Qərar (T-52).** Planın «mənbəsiz mövzu sayı» k-anonim say kimi qurulub: keçən tam həftənin mənbəsiz sualları ən azı
  5 olmalı, ən azı 5 tələbədən gəlməli və əvvəlki həftədən çox olmalıdır. Real praktikada (müəllim xülasələri) say və
  keçid verilir, mövzular portalda qalır.
- **SA-T41 həddi.** p95-də «≤ 20 %» həddi paylaşılan maşında təxminən 20–30 % ölçüldü (p50 eyni, mütləq dəyər 6 ms-dən
  az). Qalan fərq SA-T05-in tələb etdiyi ayrıca commit-dir (hər sualda bir fsync). Bu ziddiyyət açıq yazılıb, hədd
  dəyişdirilməyib.
- **Kosmetik (düzəldilməyib).** Mənbə panelində materialın adı iki dəfə görünür: üstdə ad, altda bölmə yolunun başında.
  `tests/e2e/tutor.js` bölmə yolunda adı yoxlayır.
- **Mövcud skan.** `r_admin` statistikası tutor reytinqlərini hələ `messages`-dən oxuyur (rəhbərlik marşrutu, yalnız
  hesabatda). Baza `9aee4f5`-də də belədir.

## 5. Yoxlanmayan və qalan risk

- Real provayderlə yoxlanmayıb, yalnız saxta serverlə. Prodda açmazdan əvvəl `docs/runbooks/ai.md` §6.
- `hints_only` leksikdir: tamamilə başqa sözlərlə yazılmış tapşırıq tutulmaya bilər.
- Qiymətləndirmə dəsti demo materiallarına əsaslanır. Başqa fənnin materialında keyfiyyət ayrıca ölçülməlidir.
- Windows-da iki işçi testi işləmir (fork yoxdur), PDF uşaq prosesinin yaddaş həddi yoxdur.
