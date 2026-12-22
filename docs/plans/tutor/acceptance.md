# Tutor proqramı (Task 51): yekun qəbul

Tarix: 2026-12-22. Budaq: `claude/tender-meitner-avsvvh-tutor`. Yoxlanan HEAD: `4438199`. Bu HEAD rəydən sonrakı 27
düzəlişin hamısını daşıyır. Plan: `final-plan.md`. Təhlükəsizlik düzəlişləri: `security-amendments.md`.

**Hökm: FAIL.** Bütün yoxlamalar keçir. Amma gəzintidə bir funksional qüsur tapıldı: ACC-T1 (§6). Tapşırığa görə
funksional qüsur düzəldilmir, yalnız hesabata yazılır.

Sonra ACC-T1 ayrıca commit-lə düzəldildi və reqressiya testi əlavə olundu (§6, «Düzəliş»).

## 1. Budaq

| Yoxlama | Nəticə |
|---|---|
| `git status` | yoxlamadan əvvəl təmiz idi. `HEAD` = `origin/claude/tender-meitner-avsvvh-tutor` = `4438199` |
| Bu qəbulun commit-i | `tests/integration/test_privacy.py`-də saniyə sərhədindən asılı test düzəldildi (§2), bu sənəd yeniləndi. Hər ikisi push olundu |

## 2. Yoxlamalar

| Yoxlama | Nəticə |
|---|---|
| `ruff check .` | `All checks passed!` |
| `mypy` | `Success: no issues found in 167 source files` |
| `node --check frontend/js/*.js` | 42 fayl, xəta yoxdur |
| `python tools/i18n.py stats` | en və ru: ui 3650/3650, server 1838/1838, content 1520/1520 (100 %) |
| `python tools/i18n.py lint` | `LINT: 63 finding(s)`: baza `9aee4f5` ilə eynidir, yeni tapıntı yoxdur |
| `tests/security/test_authz_matrix.py` | 419 marşrut, fərq yoxdur. Pytest: 3 test keçdi |
| `python tools/queryplan.py --dataset university` | çıxış kodu 0. Tutor marşrutlarında tam skan yoxdur: `ask`, `history`, `insights`, `insights?weeks=26`, `admin/ai`, müəllimin ana səhifəsi, `consent`. Yoxlama 30 238 `ai_events` və 4 788 `ai_usage` sətri üzərində aparıldı. Skanlar yalnız `leader` ssenarisindədir. O ssenari yalnız hesabatdır və bazadakı vəziyyətlə eynidir |
| `python tools/eval_tutor.py tests/eval/tutor_az.jsonl` | **PASS**. 94 sətir, onlardan 12 en və 12 ru. Mənbə 30/32, mənbəsiz 8/8, Sokratik 10/10, en 6/8, ru 8/8, inyeksiya 4/4, tapşırıq 6/6, izah 4/4, düşmən 14/14. Uydurma cavab 0, sitatsız bənd 0, Sokratik sızma 0. p50 3,9 ms, p95 7,4 ms. CI dəsti `tests/integration/test_tutor_eval.py` ilə işlədir |
| `python -m pytest -q` (tam dəst, 26 dəq.) | 3767 keçdi, 5 keçildi (mövcud şərtlər), 2 düşdü. Hər ikisi tutor-a aid deyil və tək işlədildikdə 3/3 keçir: |
| ↳ `test_privacy.py::test_no_retention_setting_…_old_reset_links_go` | Test vaxtı iki dəfə oxuyurdu: `store.now()` sətri yazanda və müqayisə edəndə. Arada saniyə dəyişəndə düşürdü (`…:56` ≠ `…:57`). Test Integrity B5-dən gəlir. Düzəliş: dəyər bir dəfə götürülür və müqayisə ona qarşı aparılır. Fayl tək işlədildi: 45 keçdi |
| ↳ `test_push_page.py::test_a_delivered_push_shows_its_title_text_and_page` | Brauzer gözləməsi vaxt aşdı (`d["both"]` boş qaldı). Bu, tam dəst və gəzinti eyni vaxtda işləyəndə baş verdi. Test Task 50-dən gəlir, kod dəyişmədi. Tək işlədildi: 3/3 keçdi |

## 3. Brauzer gəzintisi

Şərait: `git archive HEAD`, qovluq `/tmp/.../tutor/acc`. Təzə data qovluğu, demo rejimi, port 5502, Chromium. Hər rol üç
dildə (az, en, ru) iki endə yoxlandı: 1440 və 390 px. Konsolda xəta, 5xx cavab və üfüqi sürüşmə olmadı
(`errors: []`, hər addımda `wide: false`).

| Addım | Nəticə (1440 və 390, az/en/ru) |
|---|---|
| Tələbə (aysel) ELM-2105 tutorunu açır. Rejimlər öz dilindədir: Sokratik/İzah/Məşq, Socratic/Explain/Practice, Сократический/Объяснение/Практика | ✓ |
| İzah sualı: «Om qanunu nədir?», «What does Ohm's law state?», «Что гласит закон Ома?». Cavab sualın dilindədir, sitat materialın dilində qalır. Sitat sayı 1–2 | ✓ |
| Cavabdakı `[1]` işarəsi açılır. 1440-da sağ paneldə, 390-da alt vərəqdə «1 Om qanunu» görünür. «Materialda aç» düyməsi materialı açır, «Om qanunu» bölməsinə sürüşdürür və bölmə görünür | ✓ |
| Cavab qiymətləndirilir: `aria-pressed=true`. Cavab kopyalanır | ✓ |
| Açıq tapşırıq haqqında Sokratik sual (az/en/ru). Üç dildə «Yalnız ipucu» nişanı və «Tapşırıq: Ev tapşırığı: Üçfazalı dövrələr» görünür. Cavab 1-ci addımdır və həll vermir | ✓ |
| Mənbəsiz sual: «Tranzistor necə işləyir?» / «How does a transistor work?» / «Как работает транзистор?». Cavab dürüstdür: «materiallarda tapmadım». Sitat yoxdur. «Materialda tapılmadı» nişanı var | ✓ |
| «Müəllimə göndər»: üç dildə uğur bildirişi çıxır | ✓ |
| Müəllim (rauf) «Tutor rejimləri»ndə «Məşq»i söndürür və saxlayır. API `["socratic","explain"]` qaytarır, yenidən yükləmədən sonra açar sönülü qalır. Sonra yenə yandırır | ✓ |
| Müəllimin «Analitika» bölməsi: 7 bölmə öz dilindədir (həftəlik say, mövzular, cavabsız mövzular, yanlış təsəvvürlər, yalnız ipucu verilən tapşırıqlar, bloklanan cəhdlər, yönləndirilmiş suallar). Tələbə adı görünmür | ✓ |
| «Tələbə sualları»nda 3 yönləndirilmiş sual görünür. Müəllim birini cavablandırır. Tələbə «Sualınıza cavab təsdiqləndi» bildirişini alır | ✓ |
| İmtahan açılır: müəllim 4 sual yaradır, onları imtahan sualı kimi təsdiqləyir, bu gün üçün imtahan qurur və açır. Tələbədə tutor bağlanır: «İmtahan davam edir», `data-reason=exam_open`, sual sahəsi bağlıdır, API 423 qaytarır. Mətn üç dildədir. İmtahan bağlananda sual yenə 200 qaytarır | ✓ |
| Admin «AI tutor və model» səhifəsini açır. Açar sahəsi yoxdur. Provayder oflayndır və yalnız oxunur. İstifadə cədvəlində 7 sətir var. «AI modelindən istifadə» qiymət olmadan açılanda 400 qaytarır: «Xarici AI xidməti üçün qiymət və aylıq büdcə…». Qiymət, büdcə (50) və fənn limiti (200) yazıldıqdan sonra saxlanılır. `effective=false`, `not_configured`. «Bağlantını yoxla» deyir: «LLM konfiqurasiya edilməyib». Auditdə «AI ayarları dəyişdi» var | ✓ |
| Sitat çipi (cavabın altındakı «1 Mühazirə 1… · Om qanunu» düyməsi) | **✗ ACC-T1** (§6) |

Ekran şəkillərinə baxıldı: tələbə en 1440 və ru 390, müəllim analitikası ru 390, admin en 390, imtahan bloku az 390.

## 4. Prod yoxlaması

Şərait: `ZEKA_MODE=prod`, təzə data qovluğu (0700). Açar faylı data qovluğundan kənardadır (0400). Port 5503.

- `manage.py migrate` bütün miqrasiyaları tətbiq etdi, o cümlədən 0510–0513. `status` xəbərdarlıqları təzə bazaya
  uyğundur: SMTP yoxdur, ikinci admin yoxdur. `create-admin --username qebul` müvəqqəti parol çap etdi.
- `/healthz` 200 qaytardı. `/api/auth/demo` 404 qaytardı.
- Yanlış parol 401 qaytardı, en mətni: «Incorrect username or password». Müvəqqəti parolla giriş `mfa_enroll` və
  `must_change` qaytardı. Bu vəziyyətdə `/api/admin/ai` 403 verdi. Parol dəyişdirildi, TOTP qoşuldu, sessiya `full`
  oldu.
- `GET /api/admin/ai`: provayder `configured: false`, `effective: false`, `not_configured`, istifadə 0, fənn yoxdur.
- `PUT /api/admin/ai` ikinci addımsız `403 step_up_required` qaytardı. `/api/auth/step-up`-dan sonra 200 qaytardı.
  `llm_enabled=true` saxlanıldı, amma `effective` `false` qaldı (SA-36). `reason_text` ru-da: «Оператор не подключил
  модель ИИ…».
- Admin tutora sual verə bilmir (403). Olmayan fənnin analitikası 404 qaytarır.
- Baza: 1 istifadəçi, 0 fənn, 0 `messages`, 0 `ai_events`, 0 `ai_usage`, 0 material. Auditdə `ai_mode` və
  `ai_settings` var.

## 5. Təhlükəsizlik düzəlişləri

`security-amendments.md`-də 31 id var (SA-T01–T14, T20–T28, T30–T32, T40–T44). Hər birinin adı ən azı bir testdə
çəkilir. Testlər bu fayllardadır: `tests/security/test_tutor_security.py`, `tests/integration/test_tutor_*.py`,
`test_ai_admin.py`, `test_ai_limits.py`, `test_privacy.py`, `test_security.py`, `test_flow_tutor.py`,
`tests/load/test_query_plans.py`, `tests/unit/test_ai_*.py`, `test_tutor.py`, `test_engine_index.py`, `test_pdftext.py`,
`test_frontend_math.py`, `tests/e2e/tutor.js`.

Rəy düzəlişlərinin də testi var:

- SEC-T-1 və TUT-R1: `test_ai_limits.py`, `test_privacy.py`;
- TUT-R2: `test_privacy.py`;
- SEC-T-2: `test_concurrency.py`;
- SEC-T-3: `test_tutor_llm.py`, `tests/unit/test_tutor.py`;
- SEC-T-4 və TUT-R3: `test_tutor_llm.py`.

Bu testlərin hamısı tam dəstdə keçdi (§2).

## 6. Açıq qüsurlar

**ACC-T1 (funksional, sonradan düzəldildi: aşağıda «Düzəliş»).**

*Nə olur.* Tutor cavabının altındakı sitat çipinə basılır (`chat.js`-də `<button class="src" data-src="N">`, N sitatın
nömrəsidir). Bu zaman səhv mənbə ilə ikinci pəncərə açılır.

*Səbəb.* Klikə iki işləyici cavab verir:

1. `chat.js` düzgün mənbəni açır: 1440 px-də sağ paneldə, 390 px-də alt vərəqdə.
2. `frontend/js/radar.js` sənədin bütün `[data-src]` klikləri üçün qlobal işləyici qeyd edir:
   `on(document, "click", "[data-src]", …)`. Bu işləyici `openSource(+b.dataset.src)` çağırır və sitatın nömrəsini
   bölmənin `id`-si kimi götürür.

*Nəticə.* `GET /api/source/chunk/1` çağırılır və «Mənbə» pəncərəsində tamam başqa bölmə açılır. Bu, bölmə #1-dir:
«Giriş». Pəncərə düzgün panelin üstünü örtür. 390 px-də o, alt vərəqin üstündə ikinci pəncərə kimi açılır. Tələbə
«Om qanunu» sitatına basıb «Giriş» mətnini görür. «Sitat dəqiq bölməni açır» tələbi çipdə pozulur.

*Harada görüldü.* Gəzintinin bütün altı görünüşündə: `chipModals = [["modal lg ","Giriş"]]`, 390-da
`[["modal lg src-sheet","1 Om qanunu"],["modal lg ","Giriş"]]`.

*Nə işləyir.* Mətndəki `[1]` işarəsi (`.cite`, `data-cite`) düzgün işləyir. Kampus köməkçisinin çipləri də eyni
`chat.js` ilə qurulduğu üçün eyni qüsura düşür.

*Nə vaxtdan.* Qüsur bazada (`9aee4f5`) də var. Tutor proqramı onu yaratmayıb.

*Niyə testlər tutmadı.* `tests/e2e/tutor.js` çipə 390 px-də basır, amma yalnız `.src-sheet`-in varlığını yoxlayır,
üstdəki ikinci pəncərəni yox.

*Təhlükəsizlik.* Təhlükəsizlik qüsuru deyil: `source_chunk` başqa fənnin bölməsinə 404 qaytarır (SA-T10).

*Düzəliş istiqaməti.* İki yoldan biri:

- `radar.js` işləyicisini öz düyməsi ilə məhdudlaşdırmaq (`.rd-cite[data-src]`);
- ya da `chat.js` çipində başqa atribut işlətmək.

Hər iki halda `tutor.js` çipdən sonra açıq pəncərə sayını yoxlamalıdır.

*Düzəliş.* İkinci yol seçildi. `chat.js`-də çip artıq `data-cite="N"` daşıyır, `data-src` yox. Söhbətin işləyicisi
yalnız `[data-cite]`-ə cavab verir: çipə də, mətndəki `[1]` işarəsinə də (`core.js` onu `data-cite` ilə qurur).
`data-src` indi yalnız Radar-dadır və həmişə bölmənin `id`-sidir: plan addımının sitatı (`.rd-cite`) və «Mənbə»
düyməsi. `radar.js` dəyişmədi. `frontend/js` və `tests`-də `data-src`/`dataset.src` işlədən başqa yer yoxdur. Kampus
köməkçisi eyni `chat.js` ilə qurulur, ona görə onun çipi də düzəldi.

*Sübut.* `tests/e2e/tutor.js`-də yeni `chip()` addımı var. O, son cavabın ilk çipinə basır, sonra bunları qaytarır:
açıq pəncərələr, `/api/source/chunk/` sorğularının sayı, sitat nömrəsi ilə gedən sorğular, göstərilən bölmənin çipin
bölməsi olub-olmaması. `tests/integration/test_tutor_page.py` gözləyir: 1280 px-də pəncərə yoxdur, 390 px-də yalnız
`modal lg src-sheet` var. Hər iki halda bir sorğu var, nömrə ilə sorğu yoxdur, bölmə düzgündür.

- Köhnə `chat.js` ilə (`git show HEAD:frontend/js/chat.js`) 3 test düşdü: `test_the_student_s_chat` və
  `test_the_screens_fit_a_phone[390/light|390/dark]`. 390 px-də nəticə belə idi: `{'dialogs': ['modal lg src-sheet',
  'modal lg'], 'fetches': 2, 'byNumber': 1, 'shown': True}`.
- Düzəlişlə: `test_tutor_page.py` 6 passed.
- Tutor, Radar və `test_a11y.py` faylları birlikdə: 276 passed.
- `ruff check .`, `mypy`, `node --check` (42 fayl) təmizdir.
- Tam dəst: 3768 passed, 5 skipped, 1 failed, 1 error (31 dəq). Düşən test
  `test_syllabus_review.py::test_a_return_answered_by_an_approval_or_a_publication_is_not_compared_again` idi. Səbəb
  `ZEKA_TX_GUARD` idi: dərc yazı kilidini 227 ms saxladı, hədd 200 ms-dir. O vaxt maşında başqa iki test qaçışı da
  gedirdi. Fayl tək qaçanda 13 passed. Bu dəyişiklik o koda toxunmur.

## 7. Qeydlər

- Mənbə panelində materialın adı iki dəfə görünür: başlıqda və bölmə yolunun başında. Batch E-də qeyd olunub.
  `tests/e2e/tutor.js` bölmə yolunda materialın adını gözləyir. Dizayn qərarı kimi saxlanılıb.
- `r_admin` statistikası tutor reytinqlərini `messages`-dən skanla oxuyur. Bu, rəhbərlik marşrutudur və yalnız
  hesabatda görünür. Bazada da belədir.
- Tələbəyə gələn bildirişin başlığı «Sualınıza cavab təsdiqləndi»dir. Bu, forumun «qəbul edilmiş cavab» mətnidir
  (Task 33). Tutor-a aid deyil.

## 8. Yoxlanmayan və qalan risk

- Real provayder yoxlanmayıb, yalnız saxta server və oflayn mühərrik yoxlanıb. Prodda açmazdan əvvəl
  `docs/runbooks/ai.md` §6-ya baxın.
- `hints_only` leksikdir: tapşırıq tamamilə başqa sözlərlə yazılarsa tutulmaya bilər.
- Qiymətləndirmə dəsti demo materiallarına əsaslanır. Başqa fənnin keyfiyyəti ayrıca ölçülməlidir.
- Windows-da iki işçi testi işləmir (fork yoxdur). PDF uşaq prosesinin yaddaş həddi yoxdur.
- Gəzinti Chromium-da aparıldı. Safari və Firefox yoxlanmayıb.
