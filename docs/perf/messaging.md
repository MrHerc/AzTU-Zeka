# Mesajlaşmanın ölçüləri (Task 52, SC-01, SC-02)

Tarix: 2026-12-22. Maşın: 4 nüvə, 15,7 GB yaddaş, Python 3.13.18, Linux. Bir server prosesi (`--workers 1`),
`ZEKA_HANDLERS=2`. Maşın paylaşılır: eyni anda başqa işlər də gedirdi, ona görə rəqəmlər təxminidir.

## 1. Sorğu planları (SC-01)

```bash
python tools/queryplan.py --dataset university        # tests/load/test_query_plans.py bunu işlədir
```

Universitet dataseti üstünə `bulk_messaging` əlavə olunur:

| Cədvəl | Sətir |
|---|---|
| `conversation_messages` | 200 016 |
| `message_terms` | 600 186 |
| `conversations` | 21 085 |
| `conversation_members` | 40 168 |
| `channel_reads` | 30 160 |
| `office_bookings` | 20 001 |
| `message_files`, `message_reports`, `messaging_restrictions`, `messaging_digests`, `channel_notices`, `office_closures`, `office_hours`, `conversation_targets` | hər biri 1 000-dən çox |

Ssenari `messaging` hər rolun öz ekranlarını açır:

- tələbə: gələn qutusu və onun ikinci səhifəsi, söhbətin səhifəsi, köhnə mesajlar, sorğu (`?after=`), sinif söhbəti, üzvlər, axtarış, şəxs axtarışı, nişan;
- tələbə həm də bir mesajı eyni açarla iki dəfə göndərir, oxundu işarəsi qoyur, şikayət edir və qəbul saatına yazılır;
- müəllim: gələn qutusu, söhbət, sinif söhbətinin seçimləri, üzvlər, mesaj, gizlətmə, qəbul saatları;
- dekanlıq və kafedra müdiri: qəbul saatlarının statistikası, gələn qutusu, nişan;
- akademik ofis: şikayət növbəsi, bağlanmış şikayətlər, şikayəti açmaq və qərar vermək;
- administrator: cəmlər.

Sonra işlər gedir: `messaging.notify`, `.digest`, `.files`, saxlama (`purge`), qəbul saatlarının xatırlatması.

Nəticə: 1 000 sətirdən böyük cədvəldə tam skan yoxdur. Yoxlamada iki skan tapıldı və düzəldi:

- **Adminin cəmləri bütün mesajları sayırdı.** İndi yalnız son 30 günün mesajları sayılır (`messages_30d`, vaxt indeksi ilə).
  Aktiv məhdudiyyətlər üçün `0523_messaging_scale.sql` indeksi əlavə olundu: `messaging_restrictions(until)`.
- **Bildiriş növbəsinin başı cədvəli `ORDER BY id LIMIT 1` ilə gəzirdi.** İndi `WHERE id = (SELECT MIN(id) …)` işlənir.

İmtahan yoxlaması (`exam.taking`, MSA-09), sorğu (MSA-50) və axtarış (MSA-51) hər mesajlaşma marşrutunda işləyir. Onların
planları da skansızdır.

Universitet datasetində bir sorğunun vaxtı:

- gələn qutusu və söhbət səhifəsi 4–6 ms;
- mesaj göndərmək 4–7 ms;
- oxundu işarəsi 4–5 ms;
- nişan 4–6 ms;
- ən yavaşı şəxs axtarışıdır (`people?q=`): ilk çağırış 137 ms, sonrakılar 10–12 ms.

## 2. Yük ssenarisi `chat` (SC-02)

```bash
python tools/loadtest.py --scenario chat --users 300 --seconds 300 --dataset faculty --fail-on-errors
```

Ssenari belə qurulub:

- 150 birbaşa söhbət var. Hər söhbətdə yük tələbəsi və onun fənninin müəllimi danışır. 40 müəllimin hər birində 3–4 söhbət olur.
- 300 virtual istifadəçinin hər biri 5 saniyədən bir öz söhbətini sorğulayır və yenisini oxundu edir.
- Hər istifadəçi 20 saniyədən bir mesaj göndərir. Müəllim tələbədən 10 saniyə sonra yazır.
- Mesajın müştəri açarı var. 503, vaxt aşımı və ya kəsilmiş əlaqədən sonra eyni açarla yenə göndərilir (MSA-08).
- Hər istifadəçi 30 saniyədən bir gələn qutusunu və nişanı oxuyur.

Nəticə (300 s, bir proses):

| Göstərici | Dəyər |
|---|---|
| Sorğular | 33 000 (110/s) |
| p50 / p95 / p99 | 1 / 4 / 187 ms |
| p95 marşrutlar üzrə | sorğu 3, gələn qutusu 3, nişan 4, oxundu 4, göndərmə 6 ms |
| 5xx, 503, 429, 4xx, əlaqə xətası | 0 |
| Qəbul olunan / bazada olan mesaj | 4 500 / 4 500 |
| İtmiş, iki dəfə yazılmış, çatdırılmamış | 0, 0, 0 |

«Çatdırılmamış» o deməkdir: qarşı tərəfin mesajının id-si istifadəçinin son sorğusunun gördüyü id-dən kiçikdir, amma
sorğu o mesajı gətirməyib.

### Ssenarinin tapdığı problem: müəllimin Radar nişanı

İlk qaçışda 40 müəllim hər 30 saniyədən bir nişan istəyirdi. Nəticə: p50 5 s, 1 300 cavab 503.

Səbəb köhnə idi. `r_radar.badge_count` müəllim üçün Radar analizini sorğunun içində canlı hesablayırdı. Keşdə ən çox 24 yazı
saxlanırdı, 25-cidə hamısı silinirdi. Ona görə 40 müəllimin hər nişanı bütün cədvəlləri yenidən oxuyurdu: fakültə
datasetində təxminən 130 ms, universitet datasetində 2,7 s. Bu müddətdə iki işləyici yer tutulu qalırdı.

Düzəliş Task 42-nin (PERF-F1) yoludur. Dövri iş `radar.summary` (15 dəq) hər fənn üzrə yüksək riskli tələbələri
`radar_course_high` ayarına yazır. Müəllimin nişanı onların müəllimin fənlərindəki sayıdır (`radar.teacher_high`). Radar
səhifəsi canlı qalır.

Düzəlişdən sonra müəllimin nişanı universitet datasetində 4–6 ms çəkir. Test:
`tests/integration/test_radar.py::test_a_teacher_s_badge_is_the_summary_s_count_of_their_courses`.

## 3. `read` ssenarisi əvvəlki baza ilə müqayisədə

```bash
python tools/loadtest.py --scenario read --users 300 --seconds 30 --dataset faculty
```

İki kod eyni maşında növbə ilə iki dəfə işlədi:

- baza: `9aee4f5`, mesajlaşmadan əvvəl;
- bu budaq.

Baza nüsxəsi `git archive` ilə götürüldü. Hər ikisi eyni `loadtest.py` ilə işlədi.

| Kod | Qaçış | sorğu/s | p50 | p95 | 5xx |
|---|---|---|---|---|---|
| baza | 1 | 146 | 1 547 | 6 260 | 14 |
| bu budaq | 1 | 148 | 1 454 | 6 402 | 26 |
| baza | 2 | 142 | 1 588 | 5 915 | 22 |
| bu budaq | 2 | 136 | 1 606 | 6 046 | 22 |

Orta sorğu/s: baza 144, bu budaq 142. Fərq −1,4 %-dir, 10 % həddindən çox aşağıdır.

`read` ssenarisi fasiləsiz 300 müştəri ilə işləyir. Bu 4 nüvəli maşında o, iki versiyada da növbə gözləmə həddinə (503)
çatır. Bu mesajlaşmanın təsiri deyil: baza da eyni cavabları verir. `docs/perf/baseline.md`-dəki 270 sorğu/s başqa maşında
ölçülüb.

## 4. Yoxlanmayanlar

- `--workers 4` ilə `chat` ssenarisi.
- `chat` ssenarisi universitet datasetində (yalnız sorğu planları ölçülüb).
- Fayl yükləməsi yükü (`POST /api/messaging/files`).
- Sinif söhbətinin 30 saniyəlik bildiriş işi minlərlə üzvlü sinifdə. Plan yoxlanıb, vaxt ölçülməyib.
