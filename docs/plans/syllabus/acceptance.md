# Sillabus proqramı: yekun qəbul (2026-12-20)

Budaq `claude/tender-meitner-avsvvh-syllabus`, HEAD `a18aaf7` (baza `810d54e`). Bu, Q-1 və Q-2 düzəlişindən sonra təkrar qəbuldur. Kod dəyişdirilmədi.
Yoxlamalar: işçi qovluqda (tam dəst, lint, tiplər, `node`) və `git archive HEAD` nüsxəsində (i18n, matris, sorğu planları, brauzer, prod).
Müstəqil yoxlama Q-1 və Q-2 düzəlişlərini təkzib edə bilmədi. Bu qəbul onun skriptini öz nüsxəsində, öz bazası ilə yenidən işlətdi.

## Nəticə

| # | Bənd | Nəticə |
|---|---|---|
| 1 | `git status` təmiz, HEAD push olunub | PASS |
| 2 | ruff, mypy, `node --check`, i18n, matris, sorğu planları, tam dəst | PASS |
| 3 | Q-1 və Q-2 brauzerdə (az/en/ru, 1440 və 390 px) | Q-1 və Q-2 düzəlib. FAIL: iki yeni kosmetik qüsur (Q-4, Q-5) |
| 4 | Prod smoke və onun batch hissəsi (`ZEKA_MODE=prod`, təmiz baza) | 36/36 keçdi. FAIL: bildirişdə yanlış cümlə (Q-3) |
| 5 | Hər təhlükəsizlik düzəlişinin testi var və keçir | PASS |

**Ümumi qərar: FAIL.** Q-1 və Q-2 bağlandı. Bütün qapılar yaşıldır. Səbəb üç yeni kiçik qüsurdur: Q-3 (mətn), Q-4 və Q-5 (kosmetik). Qayda belədir: «PASS yalnız heç nə səhv olmayanda».

## 1. Git

- `git status -sb`: `## claude/tender-meitner-avsvvh-syllabus...origin/claude/tender-meitner-avsvvh-syllabus`. Qabaqda commit yoxdur, dəyişiklik yoxdur.
- `git fetch` sonra `git rev-parse HEAD origin/...`: hər ikisi `a18aaf716a94…`.

## 2. Statik yoxlamalar və testlər

| Yoxlama | Nəticə |
|---|---|
| `ruff check .` | `All checks passed!` |
| `mypy` | `Success: no issues found in 140 source files` |
| `node --check frontend/js/*.js` | 35 fayl, 0 xəta |
| `tools/i18n.py stats` | en və ru: ui 3058/3058, server 1473/1473, content 1512/1512 (100%) |
| `tools/i18n.py lint` | 65 tapıntı, `829f43f`-dəki kimi. Yeni tapıntı yoxdur. |
| `tools/i18n.py extract` + `build` (arxiv nüsxəsində) | Tərcüməsiz açar 0, problem 0. `git status` boşdur: heç bir fayl dəyişmir. Əvvəlki qəbuldakı 47 köhnə yer nişanı da artıq yoxdur. |
| `tests/security/test_authz_matrix.py` (skript və pytest) | Skript yenidən yazanda `matrix.json` dəyişmir (342 marşrut). `2 passed`. |
| `tools/queryplan.py --dataset university` | Çıxış kodu 0. Oxu, qarışıq, imtahan, sillabus, cədvəl və ekran ssenarilərində tam skan yoxdur. Rəhbərliyin 13 məlum skanı əvvəlki ilə eynidir (yeni 0). Sillabus cədvəlləri: fənn 2 513, versiya 2 400, şərh 2 400. İcmal hər səhifədə 8 sorğu edir. |
| Tam dəst `python -m pytest -q` | `2424 passed, 2 skipped, 4 warnings in 814.87s`, çıxış kodu 0. Vaxt qoruyucusu düşmədi, təkrar lazım olmadı. Atlananlar SEB vektorlarıdır (sahibin faylı). Xəbərdarlıqlar `fork()` DeprecationWarning-dir, proqramdan kənardır. Playwright quraşdırılıb: e2e və a11y testləri işlədi. `829f43f`-dən 2 test çoxdur (Q-1 və Q-2-nin testləri). |

## 3. Brauzer gəzintisi: Q-1 və Q-2

### Necə aparıldı

- `git archive HEAD` → `scratchpad/syllabus-accfix/gate/arch`. Hər dil üçün təzə `ZEKA_DATA`, `--reset`, port 5480, `ZEKA_JOBS=0`. Batch job `service.drafts_work` birbaşa çağırıldı.
- Skript müstəqil yoxlamanın `walk.js`-idir, öz yolları ilə (`gate/walk.js`). Playwright Chromium. 1440×900 və 390×844 (mobil, 2x).
- Avtomatik yoxlamalar: JS xətası, 5xx, ekrandan geniş səhifə, axe (WCAG 2.2 AA, açıq və tünd tema).
- Əlavə olaraq: 390 px icmal sürüşdürülərək çəkildi. Qeyd formasında sahələrin yeri ölçüldü. Ekran şəkillərinə baxıldı.

### Avtomatik nəticə

| Dil | JS xətası | 5xx | Daşma | axe: icmal (1440, 390, tünd) | axe: oxu ekranı (1440, 390, açıq və tünd) |
|---|---|---|---|---|---|
| az | 0 | 0 | 0 | 0 | 0 |
| en | 0 | 0 | 0 | 0 | 0 |
| ru | 0 | 0 | 0 | 0 | 0 |

### Q-1: görülən (üç dildə eyni)

Cavab `{queued, drafts, content, unchanged}` kimi yazılıb. ru-da əvvəl kafedra öz kafedrası üçün batch başladır, ona görə tedris-in sayı 5-dir.

| Addım | Görülən |
|---|---|
| C11 | nigar 403, rektorluq 403, rauf 403, anonim 401 alır. |
| kafedra (ru) | Öz kafedrası: `{1,0,1,0}`. Mətn: «Дисциплины без прежнего силлабуса, материалов и описания: 1. Проект для них подготовлен не будет…». |
| tedris, yaz semestri 2027-Y, 1440 px | `{6,0,6,0}`. Toast və `#ov-said` qeydi: «Əvvəlki sillabusu, materialı və təsviri olmayan fənlər: 6. Onlar üçün layihə hazırlanmayacaq: rəhbər müəllimlərindən məzmun istəniləcək. Hazırlıq başa çatdıqda nəticə sizə bildiriləcək.» Layihə vəd olunmur. en və ru mətnləri doğrudur. |
| Job-dan əvvəl təkrar | `{0,0,0,0}`: «Sillabussuz fənlərin hamısı artıq növbədədir və ya rəhbər müəllimi yoxdur.» |
| Job | `drafts 0`. Versiya yazılmadı. `syllabus_draft_waits`-də 6 sətir var. Hər baş müəllim bir «Sillabus üçün məzmun lazımdır» aldı. |
| Başladanın bildirişi | tedris bir bildiriş aldı: «Sillabus layihələrinin hazırlanması başa çatdı … hazırlanmış layihələr: 0. Məzmun gözləyən fənlər: 6. Onların rəhbər müəllimlərinə … bildirilib.» en və ru-da tərcümə olunub. ru-da kafedra da öz nəticəsini aldı. Klik `#/syllabi/overview?term=2&state=content` açır, «Məzmun gözlənilir 6» seçilidir. |
| İcmal | Hər sətir «Məzmun gözlənilir» / «Awaiting content» / «Ожидается содержание»-dir. nigar və rektorluq 6 fənn, kafedra yalnız ELM-2206 görür. «Layihələri hazırla» düyməsi heç kimdə yoxdur. |
| Təkrar batch-lar | 2-ci və 3-cü batch (bildirişlər oxunandan sonra da): `{0,0,0,6}`. Job heç nə etmir. Yeni bildiriş 0. |
| Material əlavə olunur | rauf ELM-2206-ya mühazirə yüklədi (200). 390 px icmal: «Sillabus yoxdur 1», «Məzmun gözlənilir 5», düymə görünür. Batch `{1,1,0,5}`. Mətn bir layihə deyir və 5 fənnin yenidən növbəyə yazılmadığını deyir. Qeyd səhifədə qalır. Job `drafts 1` (`assistant`). tedris: «hazırlanmış layihələr: 1.» |
| Əvvəlki dərcdən köçürmə | 2027-Y-də ELM-2105 yaradıldı. Birinci batch `{1,0,1,5}`: gözləyir. ELM-2105 2026-P-də API ilə dərc olundu (200, 200, 200). Fənn yenə «Sillabus yoxdur»-dur. Batch `{1,1,0,5}`, job `drafts 1`, mənbə `copy` (ELM-2105, payız, v1). |
| Payız semestri | `{5,5,0,0}`, job `drafts 5`. Bildiriş: «hazırlanmış layihələr: 5.» İcmal: «Qaralama 5», «Dərc olunub 1», düymə yoxdur. kafedra batch-ı: `{0,0,0,0}`. |
| 390 px icmal | Tam səhifə şəklində cədvəlin altı boş çıxdı. Sürüşdürülmüş ekranda 7 sətir görünür, cədvəl öz bölgəsində yana sürüşür. Bu, Chromium-un mobil tam səhifə şəklinə aiddir, səhifənin qüsuru deyil. |

### Q-2: görülən

- ELM-2105-in oxu ekranı: nigar, kafedra və tedris. 1440 və 390 px, açıq və tünd tema.
- Placeholder yoxdur. Nümunə sahənin altında ipucu sətridir: «Məsələn: N2, həftə 3», «For example: N2, week 3», «Например: N2, неделя 3».
- `aria-describedby="nt-item-hint"` var. Mətn kəsilmir: `scrollWidth = clientWidth`, onu kəsən valideyn yoxdur.
- az və en bir sətirdir. ru-da sahə dardır, ipucu iki sətrə keçir və tam oxunur. axe 0, daşma 0.

### Tam axın (`829f43f`-də, təkrarlanmadı)

`a18aaf7` yalnız batch-ı və qeyd formasını dəyişdi. Ona görə ELM-2105-in tam axını təkrarlanmadı. `829f43f`-də hər dildə 76 ekran yoxlanmışdı: JS xətası, 5xx, 4xx, daşma və tərcüməsiz UI sətri 0 idi. Addımlar:

| Addım | Görülən |
|---|---|
| rauf ELM-2105-i hazırlayır | Boş vəziyyət materialdan qurulacağını deyir. «Layihə hazırla» 6 nəticə və 15 həftə qurur. Məqsəd yazılır. «Versiya 1 saxlanıldı». |
| Yoxlama siyahısı | Blok yoxdur. Bir xəbərdarlıq var: «Əsas dərslik göstərilməyib». «Təsdiqə göndər» aktivdir. |
| Generatorun mətni | «Kirxhof» böyük hərflə qalır. «düsturunu», «terminlərini» kimi sözlər yoxdur. «Mühazirə N» prefiksi yoxdur. Fel xəbərdarlığı yoxdur. Həftə fəaliyyətləri müxtəlifdir. Kollokvium həftənin fəaliyyətidir, mövzu qalır. |
| N3 NICE K0714-ə bağlanır | Çərçivə əhatəsi hesabatında 3 iş rolu örtülür. |
| Şərhlər | kafedra «Həftəlik plan · 15» bölməsinə, nigar «Qiymətləndirmə» bölməsinə yazır. Toast: «Şərh yazıldı: müəllimə bildiriş göndərildi». rauf-a «Sillabusa şərh yazılıb: …» gəlir. Redaktorda açıq şərh 2 → 0. |
| Göndərmə | rauf göndərir: `1:submitted`. |
| Qaytarma | kafedra növbə pəncərəsindən qeydlə qaytarır. Banner: «Versiya 1 geri qaytarılıb · tarix · qeyd · Düzəldib…». |
| Düzəliş | rauf ədəbiyyata əsas dərslik əlavə edir. v2 göndərilir. Sonra yeni qaralama v3 saxlanır. |
| Yeni qaralamanın altında gözləyən versiya (SYL-W2) | Statuslar `3:draft, 2:submitted`. `pending_id=2`, əməliyyatlar `approve, return`. Oxu ekranında «Qərar ver» görünür. İcmalda vəziyyət «submitted»-dir. |
| Yenidən göndərmə | v3 göndərilir. v2 `withdrawn` olur. |
| Təsdiq | kafedra v3-ü protokol № 7, 2026-12-19 ilə təsdiqləyir. Protokol bazada saxlanır və oxu ekranında görünür. Pəncərədə qaytarılmış versiyadan fərq göstərilir. |
| Dərc | tedris pəncərəsində icazə qutusu ilk ekranda görünür (fəndə bal var). İcazə səbəblə verilir: «Sillabus dərc olundu». Tələbəyə bildiriş getmir, çünki ilk dərcdir (C6). Səbəb bildirişlərə düşmür (0 sətir). |
| aysel açır, çap edir | Fənn səhifəsində «Sillabus» düyməsi var. Çapda QR və kod var. Damğa «DEMO — hüquqi qüvvəsi yoxdur»-dur (demo, C16). PDF 3 səhifədir. 390 px-də daşma yoxdur. |
| QR yoxlaması (anonim) | «Sillabus qüvvədədir». Kod, fənn, semestr, versiya, dərc tarixi və SHA-256 göstərilir. Nəticə mətni, məqsəd, mövzu və şəxs adları yoxdur (sızma 0). |
| Tutor, siyasət `limited` | Müəllimdə «İzah» rejimi `disabled`-dir: «Sillabusun AI siyasəti icazə vermir». API ilə genişləndirmə 400 qaytarır. Tələbənin rejimləri `socratic, practice`-dir. |
| rauf-un düzəlişi | AI qadağan edilir, ədəbiyyat əlavə olunur. v4 göndərilir, kafedra təsdiqləyir. tedris icazəsiz dərc edir, çünki sxem dəyişməyib (SA-13). Qeyd yazılır. |
| aysel-ə bildiriş | «Fənnin sillabusu yeniləndi: …» gəlir, qeydin mətni bildirişdə yoxdur. Köhnə kod «Sillabus əvəzlənib… qüvvədə olan versiya 4» göstərir. |
| Tutor, siyasət `forbidden` | Tələbə «Bu fənn üzrə tutor bağlıdır…» görür, yazı sahəsi bağlıdır, `ask` 423 qaytarır. Müəllimin kilid qutusu işarəlidir və dəyişdirilə bilmir. |
| tedris payız semestrini batch hazırlayır | «hazırlanır: 5». Job 5 layihə yazır, mənbə `assistant`-dır. İngilis dili fənni (İNG-1105) layihə alır. 9 həftəsi yer tutucudur, çünki material 5 mövzuluqdur. Bunlar göndərişdə blokdur (C2). |
| Yaz semestri (ELM-2206 və digərləri) | Material və əvvəlki sillabus yoxdur. Layihə uydurulmur. Baş müəllimlərə «Sillabus üçün məzmun lazımdır» gedir. |
| rauf ELM-2206-nı özü hazırlayır | «Materiallarda nəticə qurmaq üçün mövzu tapılmadı: N1 nəticəsini özünüz yazın». Fokus `outcomes.0.text`-dədir. Nəticə uydurulmur. Bloklar sadalanır. |
| İcmal | tedris, nigar və rektorluq 6 fənn görür. kafedra yalnız öz kafedrasının fənnini (ELM-2105) görür. nigar və rektorluq batch başlada bilmir: 403 (C11). |
| Çərçivə əhatəsi | tedris və rektorluq üçün: fənn 12, oxuna bilən 6, nəticə 26. kafedra üçün: fənn 12, oxuna bilən 1, nəticə 6. Örtülən 3 rol hər üçündə eynidir. |
| «Cədvəlim» | rauf, kafedra, nigar və tedris üçün həftələr 1–15-dir. «Həftə 16» yoxdur. «Əlavə həftə» xəbərdarlığı yoxdur. Dərslər həftə günü ilə yazılır: 1-ci həftə Çər 16.09, Cüm 18.09, B.e. 21.09. Təsdiqsiz vaxtlar bloklamadan göstərilir (C14). |
| Yoxlama limiti | Eyni dəqiqədə 57-ci sorğu 429 alır. Limit dəqiqədə 60-dır, əvvəlki ekranlar da sayılır. |

### Qüsurlar

- **Q-1 (bağlandı).** Batch indi nə edəcəyini deyir. Layihə vəd etmir. Başladana nəticəni bildirir. Məzmunu olmayan fənn icmalda «Məzmun gözlənilir» olur və dəyişiklik olmayınca təkrar növbəyə yazılmır. Yuxarıdakı cədvəl, üç dildə.
- **Q-2 (bağlandı).** Nümunə tam görünür: ipucu sətri, az/en/ru, 1440 və 390 px.
- **Q-3 (kiçik, mətn, açıq).** Baş müəllimin «Sillabus üçün məzmun lazımdır» bildirişi həmişə «{fənn}: Forma №3-ün saatları idxal olundu.» ilə başlayır. en: «the hours from Form No. 3 have been imported», ru: «часы из Формы № 3 импортированы». Mətn Forma №3 idxalı üçün yazılıb (`7858222`, 2026-12-04, bazadan əvvəl). İcmaldakı batch da onu göndərir. Prod smoke-da PS-102 kataloqdan yaradılıb, `forma3_imports` boşdur, amma bildiriş idxal olduğunu deyir. Proqram qardaş bildirişdən («Sillabus layihəsi hazırdır») Forma №3 sözünü artıq çıxarıb. Bu bildirişdə qalıb. Demoda da hər üç dildə görünür. Təklif: ilk cümləni çıxarmaq, açarı `tools/i18n.py rename` ilə dəyişmək.
- **Q-4 (kosmetik, açıq).** Qeyd formasında «Bənd» sahəsi «Bölmə» seçimindən 11–12 px yuxarıdadır. Hər üç dildə, 1440 və 390 px-də ölçüldü. Səbəb: `.row` elementləri şaquli ortaya düzür, ipucu isə sağ sütunu hündür edir. Bu, Q-2 düzəlişi ilə gəlib.
- **Q-5 (kosmetik, açıq).** Oxu ekranında 390 px-də «· Doğrulama kodu: …» ayrıca sətrə keçir və sətir «·» ilə başlayır. az və ru-da görüldü. Ayırıcı `<span>`-ın içindədir (`syllabus.js`, `70d99c3`, proqramın içində).

Düzəliş (2026-12-20, qəbuldan sonra; gəzinti təkrarlanmayıb):

- Q-3. Bildirişin ilk cümləsi çıxarıldı (`tools/i18n.py rename`). İndi yalnız lazım olanı deyir: «{fənn}: layihə üçün mühazirə materiallarını yükləyin və ya fənnin təsvirini yazın.» Mətn idxal və icmal batch-ı üçün eynidir və hər ikisi üçün doğrudur. Test: `test_syllabus_drafts.py` hər iki yolda üç dilin mətnini yoxlayır.
- Q-4. «Bölmə» və «Bənd» bir şəbəkədədir (`.syl-pair`): etiketlər eyni xəttdə bitir, sahələr bərabər başlayır. ru-da etiket iki sətir olanda da. İpucu öz sahəsinin altında qalır.
- Q-5. Oxu ekranında ayırıcı əvvəlki mətnə bölünməz boşluqla yapışır (`SEP`). Versiya sətri flex sırası deyil, adi mətndir. Ölçmə ru-da prerekvizit sətrində də «·» ilə başlayan sətir tapdı, o da düzəldi. Test: `test_syllabus_pages::test_the_note_form_s_fields_line_up_and_no_line_of_the_read_screen_starts_with_a_separator` (az/en/ru, 1440 və 390 px, bütün ekranda hər «·»).

Müstəqil yoxlama (`d7e025d`): Q-3 və Q-5 düzəlib. Q-4-ün şəbəkəsi isə sətrə keçə bilmir. Seçimin sütunu öz tam enini alır, «Bənd» sahəsi 26 px-ə sıxılır. ru 984–1112 px-də (1024x768 də) və en 984–1016 px-də sahə kartdan 7 px çıxır, səhifə yana 12–16 px sürüşür. Bu dar zolaqlar düzəlişdən əvvəl də var idi (`17a3977`), düzəliş onları genişləndirib. Kartın başlığındakı «Открытые комментарии» nişanı da ru 984–1024 px-də kartdan 3 px çıxırdı.

Düzəliş (2026-12-20, ikinci):

- Q-4. Şəbəkə yox, yuxarıya düzülən və sətrə keçən sıradır (`.row.wrap.top`). «Bənd» ən azı 10rem (160 px) enində qalır, bu en üç dildə etiketi bir sətirdə saxlayır. Yer çatmayanda «Bənd» öz sətrinə keçir. Yan-yana olanda iki sahənin yuxarısı bərabərdir. İpucu öz sahəsinin altındadır. 1440 px-də (dar yan kart) az-da yan-yanadır, en və ru-da «Bənd» «Bölmə»nin altındadır. 1024 px-də hər üç dildə altındadır, sahə 189 px-dir. `.card-h.wrap` indi həqiqətən sətrə keçir (26 kart başlığı bunu istəyirdi, qayda yalnız `.row.wrap` üçün idi). «Şərh yaz» düyməsi dar kartda iki sətrə keçir, kartdan çıxmır (ru 984 px-də 19 px çıxırdı).
- Test: `test_syllabus_pages::test_the_note_form_never_squeezes_the_item_field_at_any_width`. 320–1440 px, hər 8 px, az/en/ru: sahə ≥ 150 px, cütlük, düymə və nişan kartın içindədir, səhifə yana sürüşmür, yan-yana olanda yuxarılar bərabərdir. Eyni yoxlama `d7e025d`-nin üslublarında üç dildə 60–73 eni rədd edir. Q-4-ün əvvəlki testi indi iki halı qəbul edir: yan-yana və bərabər, ya da «Bənd» altda.

Müstəqil yoxlama (`3278d82`): Q-3, Q-4 və Q-5 düzəlib. Yeni problem redaktordadır (`/teacher/syllabus`), düzəlişlərdən əvvəl də var idi. Səhifə yana sürüşür: az 984–1072 px, ru 984–1152 px, en 984 px. 1024x768-də az 17 px, ru 44 px. Səbəb: «Ədəbiyyat» kartının başlığındakı «Əlavə et» sətrə keçmir, iş yükünün saat sahələri (90 px) dar yan sütuna sığmır. Müşahidə: redaktorun boş halı idxalı olmayan fəndə də Forma №3-ün saatlarını deyir.

Düzəliş (2026-12-20, üçüncü):

- Redaktorun yan sütunu 984–1100 px-də cəmi 176–215 px-dir. Ölçmə dörd yer tapdı: «Əlavə et» kartdan 72 px-ə qədər çıxırdı (ru, şərh nişanı ilə), saatlar 40 px çıxırdı, mənbənin adı 26 px-ə sıxılırdı, prerekvizitin silmə düyməsi 16 px-ə sıxılıb görünmürdü.
- «Ədəbiyyat» başlığı sətrə keçir (`.card-h.wrap`). İş yükünün sətri sətrə keçir: etiket əvvəl öz sözlərini bölür, saatlar yalnız söz sığmayanda alt sətrə keçir və sağda qalır. Mənbənin adı ən azı 8rem-dir, növ və silmə düyməsi birlikdə alt sətrə keçir. Prerekvizitin adı öz nişanında bölünür, düymə 34 px qalır.
- Boş hal Forma №3-ü yalnız saatları ondan idxal olunmuş fəndə adlandırır. İki yeni mətn, en və ru tərcümə olundu.
- Ölçmə (demo, ELM-2105, «Ədəbiyyat»a açıq şərh): 320–1440 px hər 2 px və 1440–2560 px hər 16 px, az/en/ru. Səhifə sürüşmür, heç nə kartdan çıxmır, heç bir sahə və ikon düyməsi sıxılmır. axe (WCAG 2.2 AA): az/en/ru, açıq və tünd, 1440/1024/390 px, pozuntu yoxdur.
- Testlər: `test_syllabus_pages::test_the_editor_never_scrolls_sideways_or_squeezes_a_field_at_any_width` (320–1440 px, hər 8 px, az/en/ru). `3278d82`-nin redaktorunda üç dildə düşür. `test_a_course_without_material_says_so_…` idxalı olmayan fəndə Forma №3-ün adını rədd edir.
- Qalan: ru 984–1090 px-də mənbənin silmə düyməsi növün altında öz sətrindədir (növ 166 px, düymə ilə birlikdə 210 px, sütun 176–210 px). Heç nə kəsilmir və kartdan çıxmır.

### Müşahidələr (qüsur sayılmadı)

- Batch bildirişində semestrin adı en və ru-da da yazıldığı kimidir: «2026/2027 tədris ili · yaz semestri: drafts prepared: 0». Bu, adlar üçün qəbul olunmuş qaydadır (`Lit`).
- Generatorun mətni S13-ün qəbul şərtlərini ödəyir. Plan bəndi 17-nin hamısı düzəlib: düstur çərçivəsi, mövzu prefiksi, təsvirə yapışan cümlə, «Saxladıqdan sonra», «Yeni layihə», «Cədvəlim» mətni və həftə günü. Nəticə cümlələri qaydalı şablon olaraq qalır, məs. «Sinusoidal cərəyan dövrələri üzrə alınan nəticələri yoxlayır». İngilis dili fənnində də belədir: ««Describing components and functions» mövzusunu izah edir». N1/N3 və N2/N4 eyni mövzuya düşür. Müəllim redaktə edir, amma sahib bunu «qalan şablon ifadəsi» sayırsa, açıq qalır.
- Sillabus ekranlarında, bildirişlərdə və yoxlama səhifəsində fənn, kafedra və semestr adları yazıldığı kimidir (`raw_i18n`, `Lit`, `810d54e`-dən gələn qayda). Demonun öz fənn səhifəsi isə məzmun kataloqundan tərcümə edir: «Theory of electric circuits». Bu, demo məzmununa xas fərqdir. Prod-da adlar reyestrdən gəlir.
- Çap rəsmi sənəddir, etiketləri Azərbaycan dilindədir (C8). Yoxlama səhifəsində universitetin adı tenant ayarından yazıldığı kimi gəlir, sənəd yoxlamasında olduğu kimi.

## 4. Prod smoke

Təzə `ZEKA_DATA`, `ZEKA_MODE=prod`, `ZEKA_PROXY_HOPS=1`, `--public-url https://zeka.example.test`. Cookie əl ilə göndərildi, çünki prod cookie `Secure`-dur. Əvvəlki skriptə batch hissəsi əlavə olundu, çünki düzəliş batch-ı dəyişdi.

- `manage.py migrate`: 0251, 0252, 0253 və 0255 tətbiq olundu. `status`: pending `-`, dəyişmiş checksum yoxdur.
- `manage.py create-admin --username boss`: «created administrator boss (id 1)», müvəqqəti parol çap olundu.
- 36 yoxlama keçdi, 0 düşdü. Əvvəlki 21 yoxlama eynidir:
  - admin parolu dəyişir və ikinci addımı qoşur. `/api/auth/demo` 404 qaytarır.
  - Fakültə, kafedra, semestr, 4 şəxs, fənn və yazılış yaradılır. Hər şəxs müvəqqəti parolla daxil olur, parolu dəyişir. İşçilər TOTP qoşur.
  - Materialsız layihə nəticə uydurmur. Müəllif təsdiq edə bilmir: 403. Cross-site təsdiq 403-dür. Kafedra protokolla təsdiq edir, tədris dərc edir: 200.
  - Çapda «Elektron imza ilə təsdiqlənməyib» var, «DEMO» yoxdur. QR ünvanı `https://zeka.example.test/verify/syllabus/…`-dur. Yoxlama səhifəsi 200, mətn və şəxs yoxdur. Naməlum kod 404-dür. Ana səhifədə DEMO yoxdur.
- Batch hissəsi (15 yoxlama). PS-102 kataloqdan, məzmunsuz yaradıldı. PS-103-ə müəllim mühazirə yüklədi (200).
  - tedris1 batch başladır: `{queued 2, drafts 1, content 1, unchanged 0}`. Job-dan əvvəl təkrar: `{0,0,0,0}`.
  - `manage.py jobs run`: `syllabus.drafts: ok`, `drafts 1`.
  - İcmal: PS-101 `published`, PS-102 `content`, PS-103 `draft`. `state=content` filtri yalnız PS-102-ni verir. Kafedra müdiri də PS-102-ni `content` görür.
  - PS-102-də versiya yaranmadı. PS-103-ün v1-i `draft`-dır, mənbə `assistant`.
  - tedris1 bir bildiriş aldı: «Sillabus layihələrinin hazırlanması başa çatdı», «2026/2027 payız: hazırlanmış layihələr: 1. Məzmun gözləyən fənlər: 1. …». Keçid `&state=content` ilə bitir.
  - Müəllim iki bildiriş aldı: «Sillabus layihəsi hazırdır» (PS-103) və «Sillabus üçün məzmun lazımdır» (PS-102). Bildirişlərdə DEMO yoxdur. PS-102-nin bildirişi Forma №3 idxalını deyir, halbuki idxal olmayıb (Q-3).
  - tedris1-in ikinci batch-ı və kafedra müdirinin batch-ı: `{0,0,0,1}`. Sonrakı job yeni bildiriş yazmadı. Tələbə batch başlada bilmir: 403.
- `manage.py jobs status`-da `syllabus.drafts` var. `jobs check`: `seal ok`. Yeganə problem `backup`-dır (nüsxə qurulmayıb), mühit səbəbidir.

## 5. Təhlükəsizlik düzəlişləri

`security-amendments.md`-dəki SA-1–SA-18 və rəydən gələn SEC-SYL-1-in hər birinin testi var. `829f43f`-də hədəfli dəst `444 passed in 259.63s` idi. Bu dəfə hədəfli dəst ayrıca işlədilmədi: bütün bu testlər `a18aaf7`-də tam dəstin içində keçdi. Dəstə daxil olan fayllar: `test_syllabus_*.py` (13 fayl), `test_syllabus_validation`, `test_syllabus_scope`, `test_authz_matrix`, `test_layers`, `test_schema_migrations`, `test_ops_alerts`, `test_privacy`, `test_frameworks`, `test_query_plans`, `test_a11y`. Q-1 və Q-2-nin testləri də tam dəstdə keçdi: `test_syllabus_drafts::test_a_batch_says_what_it_will_do_tells_its_starter_the_outcome_and_repeats_nothing_unchanged`, `test_syllabus_pages::test_the_note_form_s_example_is_a_whole_hint_read_with_its_field_in_every_language`.

| Düzəliş | Test(lər) |
|---|---|
| SA-1 | `test_syllabus_workflow::test_the_author_does_not_approve_or_publish_their_own_syllabus`, `test_syllabus_registry` |
| SA-2 | `test_syllabus_workflow::test_a_status_changed_under_the_step_writes_nothing_it_causes`, `::test_a_step_that_lost_the_race_changes_nothing` |
| SA-3 | `tests/security/test_syllabus_scope.py`, `test_syllabus_print.py` |
| SA-4 | `test_syllabus_integrity.py`, `test_schema_migrations::test_0251_…`, `test_ops_alerts::test_a_published_syllabus_whose_seal_failed_…` |
| SA-5 | `test_syllabus_print::test_a_course_without_a_version_prints_its_draft_for_the_head_only_and_runs_no_assistant` |
| SA-6 | `test_syllabus_print::test_the_verification_shows_metadata_only_and_says_the_version_is_in_force` |
| SA-7 | `test_syllabus_print::test_a_draft_prints_no_qr_and_says_so` |
| SA-8 | `test_syllabus_workflow::test_each_step_tells_who_acts_next_and_nobody_else`, `::test_a_publication_reaches_a_thousand_students_within_the_write_lock_limit`, `test_syllabus_notes` |
| SA-9 | `test_syllabus_notes.py`, `test_syllabus_scope::test_the_queue_holds_only_the_scope_s_versions` |
| SA-10 | `test_syllabus_timetable::test_who_reads_whose_times` |
| SA-11 | `test_syllabus_drafts.py` |
| SA-12 | `test_syllabus_workflow::test_a_version_with_a_block_is_not_submitted_…`, `test_syllabus_validation` |
| SA-13 | `test_syllabus_workflow::test_an_unchanged_scheme_is_published_without_a_permission_…`, `test_syllabus_validation::test_a_publication_asks_the_score_permission_only_…` |
| SA-14 | `test_syllabus_workflow::test_the_state_lists_the_newest_fifty_versions`, `::test_the_assistant_is_rate_limited_per_user`, `tests/load/test_query_plans.py` |
| SA-15 | `test_syllabus_pages.py` (`tests/e2e/syllabus.js` işə salınır) |
| SA-16 | `test_syllabus_prod.py`, üstəgəl yuxarıdakı canlı prod smoke |
| SA-17 | `test_syllabus_notes.py`, `test_layers::test_the_syllabus_assistant_never_calls_an_external_ai`, `test_privacy.py` |
| SA-18 | `test_syllabus_workflow::test_the_published_ai_policy_binds_the_tutor` |
| SEC-SYL-1 | `test_syllabus_integrity::test_the_database_refuses_a_change_of_what_was_saved_and_decided`, `::test_the_public_check_dates_a_publication_by_its_publish_step`, `test_schema_migrations::test_0253_keeps_a_publication_s_decision` |

Gəzintidə canlı da görüldü: müəllif təsdiq edə bilmir (prod). Cross-site 403-dür. Yoxlama səhifəsi yalnız metadata göstərir. Səbəb bildirişə düşmür. Limit 429 qaytarır. nigar və rektorluq batch başlada bilmir. Tutor siyasəti məcburidir.

## Yoxlanmayan və qalan risk

- Q-3, Q-4 və Q-5 düzəldilməyib. Bu tapşırıq yalnız qəbuldur.
- Gəzintinin skripti, nəticələri və ekran şəkilləri `scratchpad/syllabus-accfix/gate`-dədir, repoya yazılmayıb. Konteyner dəyişsə itəcək.
- ELM-2105-in tam axını bu dəfə təkrarlanmadı (`829f43f`-dəki nəticəyə güvənilir). `a18aaf7` o axının ekranlarından yalnız qeyd formasını dəyişdi.
- Batch job gəzintidə birbaşa çağırıldı. Prod-da `manage.py jobs run` ilə işlədi. 30 saniyəlik runner dövrünü müstəqil yoxlama ayrıca serverdə yoxlayıb, bu qəbul təkrarlamadı.
- Prod smoke loopback-də, TLS və Caddy olmadan aparıldı. SMTP yoxdur, e-poçt göndərilmədi.
- Demo bir fakültəlidir. Çoxfakültəli əhatəni yalnız testlər yoxlayır.
- Tam dəst eyni maşında başqa iki build ilə eyni vaxtda işlədi.
