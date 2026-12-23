# Hədəf serverin ölçüsü

**Hələ ölçülməyib.** Cədvəl yalnız universitetin öz serverində alınan rəqəmlərlə doldurulur. Sınaq maşınının rəqəmləri `baseline.md`-dədir və bura köçürülmür.

Canlı məlumatdan əvvəl ölçün (`docs/runbooks/release-v1.md`, addım 2). Alət öz müvəqqəti bazasını qurur, canlı bazaya toxunmur:

```bash
python tools/loadtest.py --scenario mixed --users 1000 --dataset university --seconds 300 --workers 4
python tools/loadtest.py --scenario exam --users 500 --dataset university --seconds 300 --workers 4
```

`--workers` real serverdəki `ZEKA_WORKERS` ilə eyni olsun.

| Ssenari | Hədd | Tarix | Commit | Nüvə, RAM, disk | Sorğu/san | p95 | Xəta | İtən cavab |
|---|---|---|---|---|---|---|---|---|
| `mixed`, 1000 istifadəçi | p95 < 500 ms, xəta 0 | _boş_ | _boş_ | _boş_ | _boş_ | _boş_ | _boş_ | – |
| `exam`, 500 tələbə | p95 < 500 ms, itki 0 | _boş_ | _boş_ | _boş_ | _boş_ | _boş_ | _boş_ | _boş_ |

Hədd keçilmirsə, buraxılış dayanır: əvvəl səbəb tapılır, sonra ölçü təkrarlanır.
