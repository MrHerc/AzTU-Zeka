# Messaging (Task 52): yekun qəbul (B5, SC-05)

Tarix: 2026-12-22. Budaq `claude/tender-meitner-avsvvh-messaging`. Paketlər B1–B5 (`final-plan.md` §4) bitib.

## 1. B5-in işləri

| Id | Nəticə | Sübut |
|---|---|---|
| SC-01 | Hazırdır | `tools/queryplan.py`-də `bulk_messaging` və `messaging` ssenarisi var. 200 016 mesaj və 600 186 termin üzərində 1 000 sətirdən böyük cədvəldə skan yoxdur. İki skan tapılıb düzəldi: adminin cəmləri və bildiriş növbəsinin başı (`0523_messaging_scale.sql`). `tests/load/test_query_plans.py` cədvəllərin ölçüsünü və 20-dən çox marşrutu yoxlayır. |
| SC-02 | Hazırdır | `tools/loadtest.py --scenario chat` 300 istifadəçi ilə 300 s işlədi, bir prosesdə. 5xx 0, 503 0, 429 0. Mesajların itkisi, ikiləşməsi və çatdırılmaması 0. p95 4 ms. Ssenari müəllimin Radar nişanında köhnə problem tapdı: 40 müəllimdə 1 300 cavab 503 olurdu. Düzəldi (`radar.teacher_high`). `read` ssenarisi bazadan 1,4 % aşağıdır, hədd 10 %-dir. Bax: `docs/perf/messaging.md`. |
| SC-03 | Hazırdır | Demo yazışma `content/messaging.json`-dadır. Səpənlər: `messaging.service.seed_demo`, `qa.office_hours.seed_demo`, `store.seed_messaging`. Səpmə `seed_classwork`-dən sonra gedir. İki səpmə eyni sətirləri verir. Demo tələbədə 2 söhbət və 1 sinif söhbəti var, demo müəllimdə 1 oxunmamış. Bildiriş, e-poçt və push yaranmır. Test: `tests/integration/test_demo_messaging.py`. |
| SC-04 | Hazırdır | `CLAUDE.md`-də «Messaging» bəndi və əmrlər var. Başqa sənədlər: `docs/CODEMAP.md` §2.7, `docs/DEMO.md` §12, `SPEC.md` (`messaging` modulu və meyarı), `docs/perf/messaging.md`, `docs/handover.md`. Sənədlərdəki marşrut, cədvəl və iş adları skriptlə kodla tutuşdurulub. Tapılanların hamısı adi söz və ya fayl adı idi. |
| SC-05 | Hazırdır | §2 və §3 aşağıdadır. |

### Təhlükəsizlik düzəlişlərindən B5-ə düşənlər

| MSA | Yoxlama |
|---|---|
| MSA-08 | `chat` ssenarisi 503, vaxt aşımı və ya kəsilmədən sonra eyni açarla yenə göndərir. Dublikat 0-dır. Sorğu planı ssenarisi eyni açarla iki göndəriş edir, biri 201, o biri 200 qaytarır. |
| MSA-09, 50, 51 | `exam.taking`, sorğu (`?after=`), axtarış, `people` və nişan hər rolun ssenarisində izlənir. Hamısının planı skansızdır (SC-01). |
| MSA-34 | Sənəd yoxlaması aşağıdadır. |

MSA-34-ün sənəd yoxlaması:

| Tələb | Harada |
|---|---|
| Mesajlar şifrələnmədən saxlanır | `docs/privacy/data-inventory.md` (Mesajlaşma bəndi, `conversation_messages.author_id`); məxfilik bildirişi (`privacy.js`, yeni bölmə «Şəxsi mesajlar və sinif söhbətləri»), az/en/ru |
| Kim, nə vaxt oxuya bilər (surət, çıxarış; hər ikisi auditli) | eyni yerlər; `docs/runbooks/messaging-moderation.md` |
| Silinmiş və redaktədən əvvəlki mətn 30 gün qalır | eyni yerlər; saxlama cədvəli |
| Saxlama müddəti | məxfilik bildirişi «Saxlama müddəti» (`messaging_days`) |
| Ehtiyat nüsxədə nüsxənin müddəti qədər qalır | `data-inventory.md`; məxfilik bildirişi |
| Mətn xarici xidmətə, push-a, AI-a getmir | eyni yerlər |
| Yeni söhbətin ilk açılışında bir sətir | `inbox.js`: boş söhbətdə «Yazışma universitetin qaydalarına tabedir; şikayət olunan mesajı tədris hissəsi oxuya bilər.» Qlossariyə görə «akademik ofis» əvəzinə «tədris hissəsi» yazılıb. |

## 2. `final-plan.md` §5-in əmrləri

| Əmr | Nəticə |
|---|---|
| `ZEKA_DATA=<scratch> python backend/manage.py migrate` | Hamısı tətbiq olundu, 0523 daxil. `status` qaydasındadır: ledger ok. |
| `python backend/run.py --reset --port 5520` | Demo səpildi, `/healthz` 200 qaytardı. Brauzer gəzintisi bu serverdə getdi. |
| `ruff check .` və `mypy` | Təmizdir. mypy 165 faylı yoxladı. |
| `node --check frontend/js/*.js` | Təmizdir. |
| `python tools/i18n.py lint` | 63 tapıntı var, hədd 72-dir. |
| `python tools/i18n.py extract`, `build`, `stats` | en/ru 100 %. Yeni mətn `i18n/en/messaging-b5.json` və `i18n/ru/messaging-b5.json`-dadır. |
| `python tests/security/test_authz_matrix.py` | 446 marşrut. Matris dəyişmədi: B5 marşrut əlavə etmir. |
| Mesajlaşma testləri, `test_privacy`, `test_layers`, `tests/load` | Yaşıl, tam dəstin içində. |
| `python tools/queryplan.py --dataset university` | Çıxış 0. Skan yoxdur. 54 852 ifadə yoxlanıb. |
| `python tools/loadtest.py --scenario chat --users 300 --seconds 300 --dataset faculty --fail-on-errors` | Çıxış 0. §1 SC-02-yə bax. |
| `python -m pytest -q` | §4-ə bax. |

## 3. Brauzer gəzintisi (Chromium, Playwright)

Server təzə demo ilə `127.0.0.1:5520`-də işlədi (`run.py --reset`). Skript: `walk-b5.js`. O, repozitoriyada deyil, sessiyanın
müvəqqəti qovluğundadır. Ekran şəkilləri də ordadır.

### 3.1 Demo ssenarisi (`docs/DEMO.md` §12), az, 1440 px

| # | Addım | Nəticə |
|---|---|---|
| 1 | Tələbənin gələn qutusu | Uğurlu: Rauf Əliyev, Leyla Həsənova və ELM-2105 · İT-25-1 sinif söhbəti var. Nişan 1-dir: sinif söhbətində yeni mesaj var. |
| 2 | Sinif söhbəti, tələbə yazır | Uğurlu: 4 səpilmiş mesaj var. `**qalın**` və `https://` keçidi işləyir (`rel="noopener …"`). `<img onerror>` mətn kimi qalır və skript işləmir. |
| 3 | Şikayət və axtarış | Uğurlu: şikayət 201 qaytardı. «Kirxhof» axtarışı öz yazışmasından nəticə verdi. |
| 4 | Müəllimin oxunmamışı və cavabı | Uğurlu: müəllimin nişanı 1-dir. Cavab sorğu ilə tələbəyə gəldi. |
| 5 | Müəllim gizlədir | Uğurlu: başqa tələbə «Müəllim gizlətdi» görür. |
| 6 | Qəbula yazılış | Uğurlu: Rauf Əliyevin çərşənbə aralığından yer götürüldü. |
| 7 | Müəllim günü bağlayır | Uğurlu: tələbə səbəbi və «Müəllim ləğv edib» yazısını ekranda görür. Bildirişlərdə səbəb və mövzu yoxdur. |
| 8 | Tədris hissəsi | Uğurlu: siyahıda mətn yoxdur. Səbəbsiz «Aç» bağlıdır. Səbəblə surət açılır. Qərardan sonra siyahıya qayıdır. |
| 9 | Dekanlıq və kafedra müdirinin statistikası | Uğurlu: məlumat müəllim üzrədir. Tələbə adı, səbəb və mövzu yoxdur. |
| 10 | Administrator | Uğurlu: «Mesajlaşma» kartında yalnız saylar var (son 30 gündə mesajlar). |

### 3.2 Ekranlar, az/en/ru × 1440/390 px

Hər dil və enlik üçün 11 ekran yoxlandı, cəmi 66:

- tələbə: gələn qutusu, şəxsi söhbət, sinif söhbəti, qəbul saatları;
- müəllim: gələn qutusu, sinif söhbəti, qəbul saatları;
- tədris hissəsi: şikayət siyahısı, şikayət;
- dekanlıq: statistika;
- məxfilik bildirişi.

Nəticə:

- 390 px-də heç bir ekranda üfüqi sürüşmə yoxdur, 1440 px-də də yoxdur.
- Konsol xətası, səhifə xətası və 5xx yoxdur.
- en və ru-da düymə, başlıq, menyu və etiketlərdə azərbaycanca hərf yalnız bu yerlərdə qalıb: şəxs adı, qrup kodu (İT-25-1) və «Zəka Radar» adı. Tərcüməsiz interfeys mətni yoxdur.
- Məxfilik bildirişinin mesajlaşma bölməsi üç dildə və iki enlikdə görünür.

## 4. Tam dəst

`python -m pytest -q` bir dəfə işlədi (27 dəq 17 s). Nəticə: 3 676 test keçdi, 1 düşdü, 5 buraxıldı.

Buraxılan 5 test köhnədir: SEB vektorları yoxdur, administratorun oxuma ssenariləri buraxılıb.

Düşən test `tests/unit/test_queryplan_steps.py` idi. Bu test `tools/queryplan.py`-nin addımlarını sayır. O, yeni
`messaging` ssenarisini tanımırdı: `tt["messaging"]` yox idi. Testə messaging addımlarının tam siyahısı əlavə olundu.
Yoxlamanın məqsədi dəyişmədi: hər sorğu addım kimi verilməli, generatorun içindən göndərilməməlidir.

Sonra test tək işlədildi və keçdi. `tests/unit`-in hamısı da yenidən işlədi: 1 167 keçdi, 2 buraxıldı.

Vaxt qoruyucusuna görə düşən test olmadı.

## 5. Yoxlanmayanlar və qalan risk

- `chat` ssenarisi `--workers 4` ilə və universitet datasetində işlədilməyib. Universitet miqyasında yalnız sorğu planları ölçülüb.
- Sinif söhbətinin bildiriş işi minlərlə üzvlü sinifdə yalnız plan üzrə yoxlanıb, vaxtı ölçülməyib.
- Müəllimin Radar nişanı indi 15 dəqiqəlik `radar.summary` işinin nəticəsidir. Yeni yüksək riskli tələbə nişana ən çox 15 dəqiqə gec düşür. Radar səhifəsi canlıdır.
- Brauzer gəzintisi yalnız Chromium-da, açıq temada aparılıb. Tünd tema və a11y `SCREENS` testindədir (`test_a11y.py`).
- `read` ssenarisi bu 4 nüvəli maşında baza ilə birlikdə 300 müştəridə 503-ə çatır (`docs/perf/messaging.md` §3). Bu köhnədir, mesajlaşma ilə bağlı deyil.
