# «Mənim həftəm»in ölçüləri (Task 54, S-01, S-02)

Tarix: 2026-12-22. Maşın: 4 nüvə, 15,7 GB yaddaş, Python 3.13.18, Linux. Bir server prosesi, `ZEKA_HANDLERS=2`. Maşın
paylaşılır: eyni anda başqa işlər də gedirdi, ona görə rəqəmlər təxminidir.

| Hədəf (final-plan.md, S-01 və S-02) | Ölçü | Nəticə |
|---|---|---|
| 1 000 sətirdən böyük cədvəldə tam skan yoxdur | 0 skan | uyğundur |
| `GET /api/planner/week` p95 < 150 ms | 16,4 ms | uyğundur |
| `planner.warnings`, 200 dəyişən fənn < 15 s | 1,5 s | uyğundur |
| Fənn başına yazı kilidi < 50 ms (STA-46) | ən uzunu 44,6 ms | uyğundur, ehtiyat azdır (§2) |
| `planner.digest`, 200 tələbə < 5 s | 0,3 s | uyğundur |
| İmtahan zamanı itən cavab 0 | 0 (3 000 cavabdan) | uyğundur |
| `read` ssenarisi pisləşmir | orta 252 sorğu/s, baza 221 | uyğundur |

## 1. Sorğu planları (S-01)

```bash
python tools/queryplan.py --dataset university                # tests/load/test_query_plans.py bunu işlədir
python tools/queryplan.py --dataset university --repeat 40    # planner_timing: hər GET 40 dəfə
```

Universitet datasetinin üstünə `bulk_planner` əlavə olunur:

| Cədvəl | Sətir |
|---|---|
| `planner_blocks` | 200 017 |
| `planner_warnings` | 30 073 |
| `planner_prefs` | 10 000 |
| `planner_skips` | 3 000 |

Ssenari `planner` tələbənin bütün marşrutlarını açır: həftə (üç həftə), bu gün, son tarixlər (üç süzgəc), xəbərdarlıqlar,
ayarlar, blok (yarat, köçür, sil), «Lazım deyil» və qaytarma, dörd sual, təqvim lenti, menyu nişanı. Sonra işlər gedir:
`planner.warnings` (iki dəfə), `planner.sweep`, `planner.digest` və saxlama (`planner.service.purge`).

Bütün qaçış: 48 834 ifadə, 18 ssenari. Skan yalnız rəhbərliyin `leader` ssenarisindədir; alət onu qəsdən istisna edir və
oradakı cədvəllər planner-in deyil.

Yoxlama bir skan tapdı və o düzəldildi: `repo.warning_courses` `SELECT DISTINCT course_id` ilə bütün indeksi gəzirdi. İndi
indeksdə fəndən-fənnə atlayır (rekursiv sorğu). Saxlama üçün `0542_planner_retention.sql` indeksi əlavə olundu:
`planner_skips(created_at)`.

### Sorğuların vaxtı (universitet dataseti, 40 təkrar)

| Marşrut | p50, ms | p95, ms | SQL ifadəsi |
|---|---|---|---|
| `GET /api/planner/week` | 11,0 | 16,4 | 14 |
| `GET /api/planner/week?offset=1` | 9,8 | 13,2 | 14 |
| `GET /api/planner/week?offset=-1` | 10,8 | 14,0 | 14 |
| `GET /api/planner/today` | 10,5 | 14,2 | 14 |
| `GET /api/planner/deadlines` | 7,1 | 9,1 | 8 |
| `GET /api/planner/warnings` | 8,3 | 11,7 | 18 |
| `GET /api/planner/prefs` | 5,1 | 6,3 | 4 |
| `GET /api/badges` | 6,6 | 8,1 | 13 |
| `GET /ical/{açar}` (əlavələr açıq) | 19,4 | 24,9 | 11 |

Yazılar bir dəfə ölçülüb: sual 7–14 ms, blok yaratmaq 9, köçürmək 5, silmək 6, «Lazım deyil» 7, ayarlar 8 ms.

## 2. İşlər

| İş | Həcm | Vaxt | Ən uzun yazı kilidi |
|---|---|---|---|
| `planner.warnings` | 200 dəyişən fənn, hərəsində 50 tələbə və 30 dərs; 8 407 sətir, 400 bildiriş | 1,53 s | 44,6 ms |
| `planner.warnings`, dərhal təkrar | 0 fənn | 0,00 s | 0,3 ms |
| `planner.sweep` | 206 fənn | 5,33 s | 333,8 ms |
| `planner.digest` | 200 tələbə, 200 xülasə | 0,26 s | 17,1 ms |
| `planner.service.purge` | 22 727 blok, 300 «Lazım deyil», 10 000 bağlanmış xəbərdarlıq | 0,47 s | 33,9 ms |

- Kilidin içində yalnız fərqlər yazılır. 44,6 ms ilk hesablamadır: fənnin bütün sətirləri yenidir.
- `planner.sweep`-in 333,8 ms-i datasetin bir demo fənnindəndir: ona təxminən 10 000 tələbə yazılıb. Real fəndə belə say
  yoxdur. Sweep gecə 04:30-da gedir və imtahan açıq olanda gözləyir.

## 3. İmtahan zamanı iş (STA-46)

`tools/loadtest.py --scenario exam --users 300 --seconds 300 --dataset faculty`, üstəlik eyni bazada 200 017 blok, 6 073
xəbərdarlıq və növbədə dəyişmiş fənlər. Dövri işlər yazılışın ortasında başladı (`ZEKA_JOBS_DELAY=60`).

| Göstərici | Dəyər |
|---|---|
| Qəbul olunan / serverdə olan / itən cavab | 3 000 / 3 000 / 0 |
| 5xx, 4xx, əlaqə xətası | 0, 0, 0 |
| p50 / p95 / p99 | 3 / 7 / 13 ms |
| Nəzarət lövhəsi: p95, xəta | 31 ms, 0 |
| `exam-verify` | OK |
| `planner.warnings` | `courses 20/20 · rows 808 · notices 400`: imtahan açıq olanda bir gedişdə ən çox 20 fənn |
| `planner.sweep` | `waiting: an exam is open` |
| `retention.purge` | eyni anda 164 544 köhnə blok sildi |

## 4. `read` ssenarisi baza ilə müqayisədə

`tools/loadtest.py --scenario read --users 300 --seconds 30 --dataset faculty`. Baza `33e2de4`-dür (`git archive`). İki kod
növbə ilə işlədi.

| Kod | Qaçış | sorğu/s | p50, ms | p95, ms | 5xx |
|---|---|---|---|---|---|
| baza | 1 | 211 | 1 384 | 3 160 | 0 |
| bu budaq | 1 | 220 | 1 407 | 2 865 | 0 |
| baza | 2 | 231 | 1 320 | 3 036 | 0 |
| bu budaq | 2 | 283 | 1 058 | 2 705 | 0 |

Budaq bazadan yavaş deyil. Planın «≥ 250 sorğu/s» rəqəmi hər qaçışda alınmadı, bazada da alınmadı: maşın paylaşılır.
Fərqin özü ölçü səs-küyü ola bilər, sürətlənmə kimi oxunmamalıdır.

## 5. Yoxlanmayanlar

- `--workers 4` ilə ölçü.
- Planner səhifələrinin eyni anda 300 tələbə ilə yükü: yalnız ardıcıl sorğular ölçülüb.
- Yerli modelin cavab vaxtı: model qoşulmayıb.
