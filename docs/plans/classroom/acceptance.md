# Classroom (Task 50): yekun qəbul

Tarix: 2026-12-20, qəbulun 4-cü yoxlaması. Yoxlanan: `claude/tender-meitner-avsvvh-classroom`, HEAD `97c2ec5` (= origin).
Kod dəyişdirilmədi. Brauzer gəzintisi `git archive HEAD` surətində, təzə data qovluğunda, port 5631-də aparıldı. Prod
yoxlaması ayrıca təzə qovluqda, port 5632-də aparıldı. 1-ci yoxlama `bc633c2`-də idi; onun nəticələri aşağıda qalır.

**Nəticə: FAIL.** CR-ACC-1 və onun 2-ci və 3-cü dövr düzəlişləri brauzerdə təsdiqləndi: az/en/ru, 1440 və 390 px.
Bir yeni qüsur açıq qalır (CR-ACC-2, aşağı ciddilik). Classwork-un dörd 404 mesajı en/ru-da Azərbaycan dilində qalır.
Onu müstəqil yoxlama tapdı; bu yoxlama onu API-də və brauzerdə təkrarladı. Qalan bəndlərin hamısı keçdi.

| № | Bənd | Nəticə |
|---|---|---|
| 1 | git status təmiz, HEAD push olunub | PASS |
| 2 | ruff, mypy, node, i18n, authz matrisi, sorğu planı, tam test dəsti | PASS |
| 3 | Brauzer gəzintisi: 1440 və 390 px, az/en/ru | FAIL: CR-ACC-2 (CR-ACC-1 və 2-ci, 3-cü dövrün düzəlişləri keçdi) |
| 4 | Prod yoxlaması | PASS |
| 5 | Hər təhlükəsizlik düzəlişinin testi var və keçir | PASS (SA-63-ün birləşmə hissəsi birləşmədə yoxlanacaq) |

## 1. Git

`git status -sb`: `## claude/tender-meitner-avsvvh-classroom...origin/claude/tender-meitner-avsvvh-classroom`. Qabaqda
commit yoxdur, işçi ağac təmizdir. `git rev-parse HEAD origin/…` hər ikisi `97c2ec525f95…` verdi. Tam dəstdən sonra
da ağac təmiz qaldı.

## 2. Yoxlamalar

| Yoxlama | Nəticə sətri |
|---|---|
| `ruff check .` | `All checks passed!` |
| `mypy` | `Success: no issues found in 146 source files` |
| `node --check` (`frontend/js/*.js`, `tests/e2e/*.js`, 50 fayl) | 50 fayldan heç biri xəta vermədi. `frontend/js`-in 38 faylı ES modulu kimi də təhlil olundu (`.mjs` surəti): xəta yoxdur |
| `tools/i18n.py stats` | en və ru: ui 3249/3249, server 1474/1474, content 1512/1512 (100%) |
| `tools/i18n.py extract` və `build` | Açarlar dəyişmədi: əlavə 0, silinən 0. `build` heç bir kataloqu dəyişmədi (`frontend/locales`, `backend/zeka/core/locales`). `extract` yalnız `i18n/source`-da yer qeydlərini (fayl:sətir) yeniləyir: server 25, ui 163 açar (`store.py` və `classes.js` sətirləri sürüşüb). Bu qüsur sayılmadı (O-4); fayllar geri qaytarıldı |
| `tools/i18n.py lint` | `LINT: 69 finding(s) in 173 file(s)`, əvvəlki kimi. Hamısı rəsmi sənədlərin Azərbaycan dilindəki mətnləridir. CR-ACC-2-nin dörd sətrini lint görmür: onlar sabitdə və ya `missing=` arqumentindədir |
| `tests/security/test_authz_matrix.py` | `2 passed` |
| `tools/queryplan.py --dataset university` | çıxış kodu 0, 16 152 sorğu. Tam skan yalnız `leader` ssenarisindədir (14 sorğu): alət onu bildirir, amma yıxılmır. `classwork`, `jobs`, `mixed`, `exam`, `syllabus`, `timetable` və `screens:*` ssenarilərində skan yoxdur. Classwork cədvəllərinin ölçüləri: submissions 253 354, assignments 9 529, push_outbox 1 502 |
| `python -m pytest -q` | `2741 passed, 2 skipped, 4 warnings in 1241.36s (0:20:41)`, çıxış kodu 0. Atlanan ikisi SEB vektorlarıdır; brauzer, e2e və a11y testləri işlədi. Heç bir vaxt qoruyucusu yıxılmadı, ona görə ayrıca təkrar lazım olmadı. Dəst eyni maşında başqa proqramın işləri ilə eyni anda işlədi |

## 3. Brauzer gəzintisi (Chromium, `channel: "chromium"`, Playwright 1.63)

### 4-cü yoxlamanın gəzintisi (`97c2ec5`): düzəlişlərin toxunduğu ekranlar

Hazırlıq. Bunlar fikstur məlumatıdır, tətbiqin kodu deyil. Hər şey real API ilə yazıldı:
- rauf İT-25-1-ə tapşırıq verdi. Başlıq «Referat», mətn «Bəli». Rubrika: «Tam» meyarı (təsviri «Bəli»; səviyyələr
  «Tam» (təsviri «Əla»), «Qismən», «Yoxdur») və «Referat» meyarı («Yaxşı», «Yoxdur»).
- aysel «Tam» mətnini göndərdi və «Bəli» şərhini yazdı. rauf «Əla» şərhini yazdı və «Əla» rəyi ilə qiymət verdi.
  Sonra «Yaxşı» qeydi ilə yenidən işləməyə qaytardı. aysel «Yoxdur» mətni ilə 2-ci versiyanı göndərdi. rauf rubrika
  `[1,1]`, bal 1,5, səbəb «Tam», rəy «Bəli» ilə qiymət verdi və qaytardı.
- İkinci tapşırığın başlığı «Yaxşı»dır; aysel «Əla» göndərdi, iş yoxlama növbəsindədir. Üçüncü tapşırığın başlığı
  JSON literalıdır: `{"az":"A1","en":"B1","ru":"C1"}`. Sinif lentinə «Əla» elanı yazıldı.
- Bu sözlərin hər birinin kataloqda en/ru tərcüməsi var: «Əla» → Excellent / Отлично, «Referat» → Essay / Реферат,
  «Tam» → Complete / Полностью, «Yaxşı» → Good / Хорошо, «Bəli» → Yes / Да.

Gəzinti: 3 dil × 2 en (1440×900 və 390×844 telefon) × 22 səhifə = 132 yüklənmə. Rollar: tələbə, müəllim, kafedra
müdiri, rəhbər. Səhifə xətası 0, konsol xətası 0, 5xx 0. 102 ölçmədə üfüqi sürüşmə 0. Tərcümə formaları (Excellent,
Essay, Отлично, Реферат və s.) heç bir səhifədə çıxmadı.

| Ekran | Nə göründü (az/en/ru, 1440 və 390) |
|---|---|
| Tələbənin tapşırıq səhifəsi | Rubrikanın sətir başlıqları «Tam», «Referat»; səviyyələr «Tam, Qismən, Yoxdur, Yaxşı, Yoxdur». Altı görünüşün hamısında yazıldığı kimidir; `text-transform` `none`-dur. Mətn «Bəli», rəy «Bəli», səbəb «Tam», qeyd «Yaxşı», versiyalar «Tam» və «Yoxdur», şərhlər «Bəli» və «Əla» da yazıldığı kimidir. Etiketlər dilə görədir: «Returned» / «Возвращено», «chosen» / «выбрано». Fənn adı tərcümə olunur («Theory of electric circuits», «Теория электрических цепей»). Ekran şəkillərinə baxıldı: en 390 və ru 390 (sürüşdürmədən sonra) |
| İşlərim | «Qaytarılıb» tabında «Referat», «Göndərilib» tabında «Yaxşı» yazıldığı kimidir. Tab adları dilə görədir: «Returned», «Missing»; «Возвращено», «Не сдано» |
| JSON literalı başlıq | Tapşırıq səhifəsində və İşlərim-də `{"az":"A1","en":"B1","ru":"C1"}` olduğu kimi görünür. Bildirişdə «New assignment: {"az":"A1",…}» və «Новое задание: {"az":"A1",…}» görünür: literal dilə görə açılmır |
| Bildirişlər | Başlıq dilə görədir, yazılmış hissə olduğu kimidir: «Score returned: Referat», «Оценка возвращена: Referat», «Work received: Referat». Elanın mətni «Əla» hər dildə eynidir. Bazada başlıq T3, elan mətni `lit3` kimi saxlanıb |
| Fənn səhifəsi və sinif lenti | Elan «Əla» tələbənin fənn səhifəsində və müəllimin «Lent» tabında hər dildə yazıldığı kimidir |
| Siniflərim və yoxlama növbəsi | Sinif kartları göstərildi. Növbənin 4-cü səhifəsində «Yaxşı» yazıldığı kimidir |
| Sinif səhifəsi | «Tapşırıqlar» tabında «Referat», «Yaxşı» və JSON literalı var. «Tələbələr» matrisinin başlıqları da belədir; böyük hərfə çevrilmir (`innerText` ilə oxundu) |
| Vəziyyət və qiymətləndirmə | Başlıq «Referat». Rubrika seçimi «Tam / Qismən / Yoxdur» və «Yaxşı / Yoxdur»; rəy sahəsində «Bəli»; səbəb «Tam»; şərhlər «Bəli» və «Əla». Etiketlər dilə görədir («Оценивание», «Возвращено», «Сохранить и дальше»). Ekran şəklinə baxıldı: ru 1440 |
| Kafedra müdiri (`/dept/classes/1`) | «Referat» və «Yaxşı» yazıldığı kimidir |
| Fənn nişanları (2-ci dövr) | Tələbənin və müəllimin ana səhifəsində ağ yazının kontrastı ən azı 4,58:1-dir: ELM 6,71, KOMP 4,82, RİY 4,58, FİZ 5,70, QRF 4,83, İNG 4,60 |
| Qaranlıq tema (3-cü dövr) | `.badge.b-coral` hər yerdə 5,69:1-dir: «Sabitlənib» / «Pinned» / «Закреплено» (tələbənin ana səhifəsi), «Qiymətli» / «Graded» / «Оцениваемый» (testlər), «43 qeydiyyat» / «43 registrations» / «43 регистрации» (rəhbər paneli). Formadakı məcburi sahə ulduzu 6,38:1-dir. Rəhbər panelindəki bildirişin keçidinin altından xətt çəkilir |
| 404 (CR-ACC-2) | `/#/student/work/99999999`: en-də «Not found / Tapşırıq tapılmadı / Go back», ru-da «Не найдено / Tapşırıq tapılmadı / Назад». `/#/teacher/class/1/99999`: «Not found / Sinif tapılmadı / Go back» və «Не найдено / Sinif tapılmadı / Назад». Ekran şəklinə baxıldı: en 1440 |

### 1-ci yoxlamanın gəzintisi (`bc633c2`): tam axın

Hazırlıq. Bunlar fikstur məlumatıdır, tətbiqin kodu deyil:
- ELM-2105 sillabusu real axınla dərc olundu: rauf qaralama yaratdı, saxladı və təqdim etdi, kafedra təsdiqlədi, tədris
  şöbəsi dərc etdi. Fəndə bal olduğu üçün `override` və səbəb verildi. Bundan sonra `/api/courses/1/weeks` 16 həftə qaytarır.
- Demoda başqa qrupun müəllimi yoxdur. Ona görə SQL ilə elcin üçün ELM-2105-in İT-25-2 seminar vahidi əlavə olundu.
  Demo girişi müəllim üçün yalnız bir ad tanıyır: `demo_logins.teacher` bir girişlik elcin-ə çevrildi və geri qaytarıldı.
- Push xidməti əvəzinə yazıcı istifadə olundu: `comms.service._post` sorğunu şəbəkəyə göndərmir, onu yadda saxlayır.
  Vaxt `clock.now` ilə simulyasiya olundu. Hər şifrəli gövdəni brauzer öz WebCrypto-su ilə açdı (ECDH, HKDF, AES-128-GCM,
  RFC 8291). Brauzer VAPID imzasını da yoxladı (RFC 8292). Açılmış mətn CDP vasitəsilə service worker-ə verildi və
  worker bildirişi göstərdi.

| Addım | Sübut |
|---|---|
| Siniflərim | 3 sinif kartı göstərildi: KM-25-1, İT-25-1, İT-25-2, hər birində yoxlanılmamış, çatışmayan, gecikmiş və qaytarılmamış sayları var. İT-25-1 kartı açıldı |
| Tapşırıq | Formadan yaradıldı. Saxlanan dəyərlər: başlıq, son tarix `2026-12-23T18:00`, həftə 3 (mövzu sillabusdan götürüldü), komponent «Laboratoriya / məşğələ», maks. 10, iki fayl (`şərt.pdf`, `sxem.png`), rubrika (6/3/0 və 4/0; canlı cəm «10,00 / 10,00»), hədəf yalnız İT-25-1, dərc olunub |
| Tələbə görür | aysel tapşırığı ana səhifədə («bu həftə»), İşlərim-də və təqvimdə (gələn həftə, `2026-12-23`) görür. Tapşırıq səhifəsində müəllimin iki faylı, «Həftə 3» və rubrika var |
| Push abunəsi | Service worker-in əhatəsi `/` idi. «Aç» düyməsi icazəni 1 dəfə soruşdu və 1 abunə yaratdı; serverdə 1 cihaz göründü. Cavabda `endpoint` yoxdur |
| 48, 24 və 2 saat xatırlatmaları | Simulyasiya vaxtları: 12-21 18:05, 12-22 18:05, 12-23 16:05. Hər pillədə aysel-ə 1 push getdi. Hər push brauzerdə açıldı: delimiter 2, rs 4096, VAPID imzası düzgündür, açar serverin açarıdır, `aud` `https://fcm.googleapis.com`-dur, `exp` 12 saatdır, TTL 86400/86100/6900. Service worker «Son tarix 23.12.2026 18:00: …» bildirişini göstərdi. Yük minimaldır: fənn adı və «iş hələ təhvil verilməyib». Tətbiqdaxili bildirişlər: 47 alıcı (İT-25-1-in hamısı), hər tələbəyə ən çox 3, İT-25-2-yə 0. Job təkrar işlədiləndə 0 xatırlatma və 0 push verdi. Son tarix pilləsi (12-23 18:05): 45 borclu tələbə «Son tarix keçdi» aldı; aysel və s001 iş verdiyi üçün almadı; təkrar işə salanda 0 |
| Təhvil | İki fayl yükləndi, hər ikisində «yoxlanılmayıb» etiketi var, `kod.py`-da antivirus xəbərdarlığı da var. Mətn göndərildi, versiya 1 yaranıb və qəbz göstərilir. Şəxsi şərh göründü |
| Kim göndərməyib və «Xatırlat» | Siyahıda 45 nəfər var; iş verənlər bu siyahıda yoxdur. 2 nəfər seçildi, «2 tələbəyə xatırlatma göndərildi» mesajı çıxdı, hər ikisi «Müəllim xatırladır» bildirişini aldı |
| Rubrika ilə qiymət | Səviyyələrin seçimi balı avtomatik 7 etdi. Bazada: bal 7, `rubric_marks [1,0]`, rəy saxlanıb, `returned_at` boşdur. Tələbə səhifəsində bal və rəy görünmür (SA-06) |
| Yenidən işləməyə qaytarma | Qeyd yazıldı. Vəziyyət «Yenidən işləməyə qaytarılıb» oldu, tələbə bildiriş aldı və səhifədə görür. Versiya 2 göndərildi; müəllim «Versiya 2»-ni görür |
| Qiymət və qaytarma | Rubrika balı 10 verdi; rəy «Əla: …». Fərdi və «Hamısını qaytar» ilə qaytarıldı. Bazada aysel üçün v2, 10, `[0,0]`, qaytarılıb; s001 üçün 7, `[1,0]`, qaytarılıb. Jurnalda «Laboratoriya / məşğələ» = 10,0, `published`, `entered_by` rauf |
| Qiymət bildirişi | Tətbiqdaxili: «Qiymət qaytarıldı: …». Push: 2 dənə (yenidən işləmə və qiymət), ikisi də brauzerdə açıldı və göstərildi. Push-da bal və rəy yoxdur (SA-33). Tələbə səhifəsində «10,00 / 10,00», rəy və seçilmiş rubrika səviyyələri var |
| Elan | Sinif lentindən dərc olundu. 47 bildiriş getdi, hamısı İT-25-1-ə. Push açıldı və göstərildi. Tələbə elanı fənn səhifəsində görür |
| Gecikmə və çatışmama | Son tarixi keçmiş tapşırıq: təhvildən əvvəl «Çatışmır» göstərildi. Təhvildən sonra versiyada «gecikib» var. Müəllim səhifəsində 46 «Çatışmır» və 1 «Göndərilib + gecikib». İşlərim tabları: «Görüləcək 2 · Çatışmır 1 · Göndərilib 2 · Qaytarılıb 2» |
| İkinci qrupun müəllimi (elcin) | Siniflərim-də ELM-2105 üzrə yalnız İT-25-2 göstərilir. aysel-in göndərişi, faylı, şərh zənciri və qiyməti 404 verir; mövcud olmayan id də 404 verir. Bütün axın tapşırığının vəziyyətində yalnız İT-25-2 sətirləri var, aysel yoxdur |
| Ekranlar | 3 dil × 2 en × 15 səhifə = 90 yüklənmə. Üfüqi sürüşmə 0, səhifə xətası 0, konsol xətası 0, 5xx 0. Ekran şəkillərinə baxıldı: ru 1440 Siniflərim və ru 390 tapşırıq səhifəsi düzgündür. Görünüşdən kənar kartlar sürüşdürmədən sonra görünür (`core.js`-in mövcud reveal davranışı) |

### CR-ACC-1 (təsdiqləndi, aşağı ciddilik): yazılmış mətn kataloqla tərcümə olunur

Classwork cavablarında müəllimin və tələbənin yazdığı mətn `title`, `body`, `text`, `feedback`, rubrikanın
`levels[].title`-i, şərh və elan açarlarındadır. Bu açarlar `SKIP_KEYS`-də deyil, marşrutlar da `req.raw_i18n` qoymur.
`localize()` kataloq açarına tam uyğun gələn mətni tərcümə edir.

Sübut. `GET /api/assignments/7` `X-Lang: ru` ilə rubrikanı `Полностью / Qismən / Нет` kimi qaytarır, müəllim isə
`Tam / Qismən / Yoxdur` yazıb. Tələbənin ru və en səhifəsində səviyyələr qarışıq dildə görünür. `localize` birbaşa
yoxlananda: rəy `Əla` → `Отлично`, `Yaxşı` → `Хорошо`, `Bəli` → `Да`, başlıq `Referat` → `Реферат` olur.

Hansı qaydaya ziddir: CLAUDE.md («typed by a person … shown as written, never translated») və `docs/CODEMAP.md:329`
(«any response key that carries user-written text to `SKIP_KEYS`, or the handler must set `req.raw_i18n`»).

Düzəliş istiqaməti: classwork marşrutlarında `req.raw_i18n` qoyulsun, ya da bu açarlar `SKIP_KEYS`-ə əlavə olunsun.
Hər iki halda vəziyyət və etiket kodlarının lokallaşdırılması saxlanmalıdır. Bu düzəlişi ayrıca agentlə təkzib etməyə
cəhd edilmədi: qüsur canlı HTTP cavabı ilə təkrarlandı.

Düzəliş (2026-12-20, qəbulun 1-ci dövrü). `SKIP_KEYS` seçilmədi: `title` və `body` başqa marşrutlarda server mətnidir
(bildirişin JSON başlığı, xəbərlər). Classwork-un hər marşrutu cavabı `routes.as_typed`-dən keçirir. `TYPED` açarlarındakı
mətn `i18n.lit3` olur: hər dildə eyni mətn. Fənn və komponent adları, termin və T3 etiketləri əvvəlki kimi tərcümə olunur.
`store.notify` və `comms.notify_many` çılpaq `Lit` başlığı və mətni `lit3` kimi saxlayır; e-poçt, push və toplu göndəriş
də onu dəyişmir. Testlər: `tests/integration/test_classwork_typed.py` (düzəlişsiz HEAD-də 13-dən 12-si yıxılır),
`test_classwork_page.py` və `test_classes_page.py`-nin `typed/*` brauzer yoxlamaları (az/en/ru, 1440x900 və 390x844).
Köhnə bildiriş sətirləri (düz mətnlə saxlanmış) miqrasiya ilə dəyişdirilmədi.

Qəbulun 2-ci dövrü (2026-12-20). Müstəqil yoxlama əsas düzəlişi təkzib edə bilmədi və üç qalıq tapdı; üçü də kodda
təsdiqləndi və düzəldildi:
- JSON literalı kimi yazılmış başlıq (`{"az":"A1","en":"B1","ru":"C1"}`) bildirişin başlığında dilə görə açılırdı:
  `i18n._fmt` `Lit` parametrini `L()`-dən keçirirdi. İndi `Lit` parametri nə kataloqa baxır, nə də literal kimi açılır.
  Test: `test_classwork_typed.py` (tətbiqdaxili az/en/ru, e-poçt, push; düzəlişsiz yıxılır), `tests/unit/test_i18n.py`.
- Rubrikanın meyar başlığı və təsviri `.table th`-nin `text-transform: uppercase`-i ilə böyük hərflə görünürdü; en/ru
  səhifəsində «İ» «I» olurdu. `.rub-table tbody th` və sinif matrisinin tapşırıq başlığı (`.cls-matrix thead th a`)
  artıq yazıldığı kimi görünür. Brauzer testləri mətni `innerText` ilə oxuyur (az/en/ru, 1440 və 390; düzəlişsiz 12 yoxlama yıxılır).
- Tələbənin ana səhifəsində fənn nişanlarının ağ yazısı fənnin rənginə görə 3,2–3,7:1 idi. Nişanlar avatarların
  mövcud `avatarBg` köməkçisi ilə ən azı 4,5:1-ə qədər tündləşdirilir (tələbə və müəllim səhifələri). a11y testi
  bunu görmürdü: görünüşdən kənar kartlar sürüşdürmə gözləyib şəffaf qalırdı, axe onları yalnız «incomplete» sayırdı.
  `tests/e2e/a11y.js` indi `reducedMotion: "reduce"` ilə işləyir və bütün səhifəni ölçür. Bu, iki köhnə qüsuru da
  göstərdi və ikisi düzəldildi: rəhbər panelindəki bildirişin «Aç» keçidi və sillabus redaktorundakı «Məşğulluq
  vaxtlarım» keçidi mətnin içində yalnız rənglə seçilirdi (`link-in-text-block`); indi altından xətt çəkilir.

Qəbulun 3-cü dövrü (2026-12-20). Müstəqil yoxlama 2-ci dövrün üç düzəlişini təkzib edə bilmədi və bir köhnə qüsur
tapdı (reqressiya deyil); kodda təsdiqləndi və düzəldildi:
- Qaranlıq temada `.badge.b-coral`-ın yazısı 3,34:1 idi (`--coral-700` #c94b4e `--coral-50` #3a1c26 üzərində):
  tələbənin ana səhifəsində «Sabitlənib», testlərdə «Qiymətli», rəhbər panelində «43 qeydiyyat». `--coral-700`
  açılmadı: qaranlıq temada o, ağ yazının fonudur (düymə, say, tarix qutusu; 4,57:1). Qaranlıq temada mərcan rəngli
  yazı `--coral`-dır (#ee7c7e: çalarda 5,69:1, səthdə 6,38:1), `.b-navy` və `.b-blue` kimi; formadakı məcburi sahə
  ulduzu (`.label .req`, səthdə 3,76:1 idi) da. Test: `tests/e2e/a11y.js` və `test_a11y.py` 10 əsas səhifəni indi
  qaranlıq temada da yoxlayır (düzəlişsiz ana səhifə və rəhbər paneli `color-contrast serious` ilə yıxılır).

Qəbulun 4-cü yoxlaması (2026-12-20, `97c2ec5`). CR-ACC-1 və 2-ci, 3-cü dövrün düzəlişləri yuxarıdakı gəzintidə
təsdiqləndi (az/en/ru, 1440 və 390). API: `GET /api/assignments/7` `X-Lang: en` və `ru` ilə rubrikanı
`Tam / Qismən / Yoxdur` qaytarır. Rəy, səbəb, qeyd və versiyaların mətni də yazıldığı kimidir; `course` tərcümə olunur.
Düzəlişlərin testləri tam dəstdə keçdi: `test_classwork_typed.py`, `test_classwork_page.py`, `test_classes_page.py`,
`tests/unit/test_i18n.py`, `test_a11y.py`.

### CR-ACC-2 (düzəldildi 2026-12-21, birləşmə budağında): classwork-un 404 mesajları en/ru-da tərcümə olunmur

Düzəliş. Beş mətn (`GONE`, `GONE_WORK`, `GONE_FILE`, «Sinif tapılmadı», «Elan tapılmadı») `S_()` ilə işarələndi,
`extract` və `build` onları `backend/zeka/core/locales/en|ru.json`-a yazdı. Testlər `tests/integration/test_classwork_typed.py`-da:
dörd 404 az/en/ru-da HTTP ilə, və classwork kodunun hər Azərbaycan mətni (docstring-lərdən və jurnalın saxlanan səbəblərindən başqa)
en və ru kataloqunda olmalıdır: lint-in görmədiyi sabit və `missing=` da tutulur.

Nə. `backend/zeka/modules/classwork/routes.py:18`-də `GONE = "Tapşırıq tapılmadı"` və `GONE_WORK = "Göndəriş tapılmadı"`
adi sabitdir. `routes.py:226`-da «Sinif tapılmadı», `:252` və `:257`-də «Elan tapılmadı» var. Heç biri `S_()` ilə
işarələnməyib. Ona görə `extract` onları `i18n/source`-a götürmür, `build` də kataloqa yazmır. İlk ikisinin tərcüməsi
`i18n/en|ru/server-18.json`-da var («Assignment not found», «Задание не найдено»). Amma qurulmuş
`backend/zeka/core/locales/en.json` və `ru.json`-da onlar yoxdur. Son ikisinin tərcüməsi heç yoxdur. `GONE_FILE`
(«Fayl tapılmadı») və «Fənn tapılmadı» tərcümə olunur. `i18n stats` 100% göstərir, `lint` bu dörd mətni görmür.
CR-ACC-1-in reqressiyası deyil: classroom quruluşundan qalıb (CW-07, CW-24). Müstəqil yoxlama tapdı.

Sübut (bu yoxlama, port 5631). `X-Lang: en` və `ru` ilə: `GET /api/assignments/99999999` → «Tapşırıq tapılmadı»,
`GET /api/submissions/99999999` → «Göndəriş tapılmadı», `GET /api/classes/1/99999` → «Sinif tapılmadı»,
`PUT` və `DELETE /api/posts/99999999` → «Elan tapılmadı». Eyni anda `/api/courses/99999/assignments` en-də
«Course not found», ru-da «Дисциплина не найдена» qaytarır. Brauzerdə: yuxarıdakı cədvəlin 404 sətri.

Hansı qaydaya ziddir: CLAUDE.md, «Any new user-visible string must be wrapped, then extract → translate → build».

Düzəliş istiqaməti: dörd mətni `S_()` ilə işarələmək, `extract`, «Sinif tapılmadı» və «Elan tapılmadı» üçün en/ru
tərcüməsi (`i18n/BRIEF.md`, `STYLE.md`), `build`, `stats` 100%. Test: dörd 404-ün hər biri `X-Lang: en` və `ru` ilə
tərcümə olunmuş mesaj qaytarsın.

### Müşahidələr (qüsur sayılmadı)

- O-1. Eyni fənnin seminar müəllimi (elcin) başqa qrupa verilmiş tapşırığın səhifəsini açır: başlıq, mətn, fayllar
  və 0 sətir görünür. Lektorun qaralamalarını da görür (`_mine` fənn səhifəsinə əsaslanır). Tələbə işi görünmür.
  Dizayna uyğundur.
- O-2. Bildirişlərdə fənn adı yazıldığı kimi (`Lit`) qalır. Demoda en/ru bildirişində fənn adı Azərbaycan dilində
  görünür, səhifədə isə tərcüməsi görünür. Qaydaya uyğundur.
- O-3. `manage.py jobs status` 30 saniyəlik job-ları «every 0 min» kimi göstərir (`push.send`, `timetable.work`). Bu
  bazadakı formatdır, classroom-a aid deyil.
- O-4. `i18n/source/*.json`-dakı yer qeydləri (fayl:sətir) köhnədir: server 25, ui 163 açar. `extract` onları
  yeniləyir. Açar və tərcümə dəyişmir, CI bunu yoxlamır.

## 4. Prod yoxlaması (`ZEKA_MODE=prod`, təzə data qovluğu)

4-cü yoxlamada təkrarlandı: düzəlişlər server davranışına toxunur (`i18n._fmt`, `store.notify`, classwork cavabları).
- `manage.py migrate` bütün miqrasiyaları tətbiq etdi, o cümlədən 0500–0508; `status`: `pending: -`.
  `create-admin --username qebul` müvəqqəti parol çap etdi.
- Server qalxdı. `/healthz` 200 verir. `/api/auth/demo` 404 verir: prod-da demo marşrutu yoxdur.
- Yanlış parol 401 verdi; en-də mesaj «Incorrect username or password»-dur. Müvəqqəti parolla giriş `must_change` və
  `mfa_enroll` qaytardı. Bu vəziyyətdə `/api/admin/classwork` 403 verdi («Əvvəlcə ikinci addımı tamamlayın»). Parol
  dəyişdirildi, TOTP qoşuldu, sessiya `full` oldu.
- `GET /api/admin/classwork` `{"uploads": true}` qaytardı. `PUT false`, sonra `PUT true` işlədi; auditdə
  `classwork_uploads_off` və `classwork_uploads_on` sətirləri var.
- `GET /api/admin/push`: `source: file`, `key_ok`, barmaq izi var, gizli açar cavabda yoxdur. `manage.py push-key`
  yalnız mənbəni, barmaq izini və abunə sayını çap edir.
- Admin üçün `/api/classes`, `/api/me/work`, `/api/courses/1/assignments`, `/api/assignments/1`, `/api/classes/review`
  hamısı 403 verir. Mesaj dilə görədir: en «You do not have permission to access this section», ru «У вас нет доступа к
  этому разделу».
- `/sw.js` 200 verir, `text/javascript` və `no-cache` ilə. Manifest `application/manifest+json` ilə gəlir.
  `/api/push/key` 87 simvol qaytarır. `index.html` manifestə bağlanır.
- Baza: 1 istifadəçi, 0 fənn, 0 tapşırıq, 0 göndəriş, 0 elan, 0 abunə. Demo məlumatı yoxdur (SA-60).
  Fayl icazələri: `vapid.json` 0600, `uploads` 0700, data qovluğu 0700. VAPID gizli açarı bazanın dump-ında yoxdur.
- `manage.py jobs run` prod-da hamısını `ok` işlətdi: `classwork.digest`, `.files`, `.publish`, `.remind`,
  `.similarity`, `push.send`, `retention.purge`. Server jurnalında xəta yoxdur.

## 5. Təhlükəsizlik düzəlişləri (`security-amendments.md`)

Hər id-nin testi var və 4-cü yoxlamanın tam dəstində keçdi (0 uğursuz):

| Id | Test |
|---|---|
| SA-01 | `test_classwork_files.py`, `test_assignments.py`, `tests/migration/test_classwork_migration.py` |
| SA-02, SA-03 | `tests/security/test_classwork_scope.py` (+ `test_classwork_remind.py`, `test_classwork_publish.py`, `test_push_api.py`) |
| SA-04 | `test_classwork_scope.py`, `test_classes_head.py`, `test_classes.py`, `test_classwork_comments.py` |
| SA-05, SA-18 | `test_similarity.py` (+ SA-18: `test_layers.py`) |
| SA-06 | `test_classwork_submit.py`, `test_my_work.py`, `test_rubric.py`, `test_privacy.py`, `test_classwork_notify.py`, `test_demo_classwork.py` |
| SA-07 | `test_classwork_publish.py`, `test_my_work.py`, `test_classwork_edit.py`, `test_classwork_copy.py`, `test_classwork_notify.py` |
| SA-08 | `test_class_posts.py`, `test_classwork_comments.py`, `test_classwork_edit.py` |
| SA-10–13, SA-17 | `test_classwork_files.py` |
| SA-14, SA-16 | `tests/unit/test_filecheck.py` |
| SA-15 | `test_classwork_files.py`, `test_classwork_page.py`, `test_push_page.py`, e2e `classwork.js`, `push.js` |
| SA-19 | `test_classwork_page.py`, `test_classes_page.py` (e2e) |
| SA-20 | `test_classwork_submit.py`, `test_classwork_migration.py` |
| SA-21, SA-23 | `test_classwork_grade.py` (+ SA-21: `test_rubric.py`) |
| SA-22 | `test_classwork_edit.py`, `test_rubric.py`, `test_classwork_remind.py` |
| SA-30 | `test_push_api.py`, `test_push_page.py` (e2e) |
| SA-31 | `test_push_api.py` |
| SA-32, SA-37 | `test_push_send.py` |
| SA-33 | `test_classwork_notify.py`, `test_push_send.py`, `test_push_outbox.py`, `test_class_posts.py`, `test_classwork_grade.py`, `test_classwork_comments.py`, `test_classwork_remind.py` |
| SA-34 | `test_push_page.py` (statik və e2e) |
| SA-35 | `test_push_send.py`, `test_push_api.py`, `test_push_key.py`, `test_backup_restore.py` |
| SA-36 | `tests/unit/test_webpush.py` (öz duzu və efemer açarı, `random` yoxdur, xətada gizli bayt yoxdur, RFC 8292); gəzintidə `exp` 12 saatdır |
| SA-38 | `test_push_send.py`, `test_push_api.py` |
| SA-39 | `test_push_api.py`, `test_push_key.py` |
| SA-40 | `test_class_posts.py`, `test_classwork_grade.py`, `test_classwork_comments.py`, `test_classwork_reminders.py`, `test_classwork_edit.py`, `test_classwork_remind.py` |
| SA-41 | `test_classwork_reminders.py`, `test_push_outbox.py` |
| SA-42 | `test_classwork_fuzz.py`, `test_classwork_page.py`, `test_classes_page.py`, `test_push_page.py`, `tests/unit/test_rubric.py` |
| SA-50 | `test_privacy.py` |
| SA-60 | `test_push_send.py`, `test_push_api.py`, `test_push_key.py`, `test_classwork_files.py`, `test_modes.py`; prod yoxlaması |
| SA-61 | `tests/load/test_query_plans.py`; `queryplan.py --dataset university` |
| SA-62 | `test_classwork_files.py`, `test_push_key.py` |
| SA-63 | Classwork tərəfi canlı yoxlandı: admin-ə müəllim qrantı verildi (SQL ilə, başqa admin adından), sessiya müəllim roluna keçdi. `/api/classes` `cards: []`, `/api/classes/review` boş siyahı, fənn, tapşırıq, vəziyyət və göndəriş 404, `/api/me/work` 403 verdi; qrant sonra silindi. Dekoratorla rədd `test_classwork_scope.py`-dadır. Vahid dəyişikliyinin integrity qaydasına düşməsi birləşmə testidir və bu budaqda mümkün deyil |

## Yoxlanmadı və qalıq risk

- CR-ACC-2 açıqdır: classwork-un dörd 404 mesajı en/ru-da Azərbaycan dilində görünür.
- Real push xidmətləri (FCM, Mozilla, Apple) yoxlanmadı. 4-cü yoxlamada push və e-poçt brauzerdə açılmadı:
  `store.notify` dəyişikliyini `test_classwork_typed.py` (e-poçt, push, toplu göndəriş) və bazadakı bildiriş
  sətirləri yoxladı. Push brauzerdə 1-ci yoxlamada açılmışdı (`bc633c2`).
- 4-cü yoxlamada xatırlatmalar, fayl təhvili, «Xatırlat», gecikmə və ikinci qrupun müəllimi brauzerdə təkrar
  gəzilmədi. Düzəlişlər onlara toxunmur; 1-ci yoxlamanın nəticəsi qalır, tam dəst keçdi.
- Sillabus redaktorundakı «Məşğulluq vaxtlarım» keçidi brauzerdə ayrıca ölçülmədi; onu a11y testi yoxlayır.
- Sakit saatlar, redaktə və uzatma yalnız dəstdə yoxlandı. Windows və `--workers N` yoxlanmadı.
- Integrity ilə birləşmədə SA-30 və SA-63-ün birləşmə testləri hələ qalır.
- Tam dəst və gəzinti qonşu proqramların işləri ilə eyni 4 nüvədə işlədi.
