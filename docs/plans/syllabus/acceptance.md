# Sillabus proqramı: yekun qəbul (2026-12-20)

Budaq `claude/tender-meitner-avsvvh-syllabus`, HEAD `db03916` (baza `810d54e`). Bu, Q-3, Q-4 və Q-5 düzəlişlərindən sonra təkrar qəbuldur (`d7e025d`, `3278d82`, `db03916`). Kod dəyişdirilmədi.
Yoxlamalar: işçi qovluqda (tam dəst, lint, tiplər, `node`) və `git archive HEAD` nüsxəsində (i18n, matris, sorğu planları, brauzer, prod).
Müstəqil yoxlama `db03916`-da problem tapmadı: Q-3, Q-4, Q-5 və redaktorun yana sürüşməsi düzəlib. Bu qəbul öz skriptləri ilə, öz bazası ilə yenidən yoxladı.

## Nəticə

| # | Bənd | Nəticə |
|---|---|---|
| 1 | `git status` təmiz, HEAD push olunub | PASS |
| 2 | ruff, mypy, `node --check`, i18n, matris, sorğu planları, tam dəst | PASS |
| 3 | Q-3, Q-4, Q-5 və redaktor brauzerdə (az/en/ru, 1440 və 390 px) | Q-3, Q-4, Q-5 düzəlib. FAIL: yeni kosmetik qüsur (Q-6) |
| 4 | Prod smoke və onun batch hissəsi (`ZEKA_MODE=prod`, təmiz baza) | PASS: 41/41, Q-3-ün 5 yeni yoxlaması daxil |
| 5 | Hər təhlükəsizlik düzəlişinin testi var və keçir | PASS |

**Ümumi qərar: FAIL.** Q-3, Q-4 və Q-5 bağlandı. Bütün qapılar yaşıldır. Səbəb bir yeni qüsurdur: Q-6 (kosmetik). «Versiyalar» kartında versiyanın mətn sütunu 5–28 px-ə sıxılır. Tarix status nişanının altına düşür, «·» öz sətrində qalır. Redaktorda 1440, 1024 və 390 px-də görünür. Qayda belədir: «PASS yalnız heç nə səhv olmayanda».

## 1. Git

- `git status --short`: boş. Qabaqda commit yoxdur.
- `git fetch` sonra `git rev-parse HEAD origin/...`: hər ikisi `db039161b7a0…`.
- Tam dəst işçi qovluqda işlədi, sonra `git status` yenə boş idi.

## 2. Statik yoxlamalar və testlər

| Yoxlama | Nəticə |
|---|---|
| `ruff check .` | `All checks passed!` |
| `mypy` | `Success: no issues found in 140 source files` |
| `node --check frontend/js/*.js` | 35 fayl, 0 xəta |
| `tools/i18n.py stats` | en və ru: ui 3060/3060, server 1473/1473, content 1512/1512 (100%). ui-də 2 sətir çoxdur: redaktorun boş halının iki yeni mətni (`db03916`). |
| `tools/i18n.py lint` | 65 tapıntı, əvvəlki kimi. Yeni tapıntı yoxdur. |
| `tools/i18n.py extract` + `build` (arxiv nüsxəsində) | Tərcüməsiz açar 0, problem 0. `git status` boşdur: heç bir fayl dəyişmir. Köhnə «Forma №3-ün saatları idxal olundu» mətni heç bir kataloqda yoxdur. |
| `tests/security/test_authz_matrix.py` (skript və pytest) | Skript yenidən yazanda `matrix.json` dəyişmir (342 marşrut). `2 passed`. |
| `tools/queryplan.py --dataset university` | Çıxış kodu 0, 13 955 sorğu, 13 ssenari. Oxu, qarışıq, imtahan, sillabus, cədvəl və ekran ssenarilərində tam skan yoxdur. Rəhbərliyin 13 məlum skanı əvvəlki ilə eynidir (yeni 0). Sillabus cədvəlləri: fənn 2 513, versiya 2 400, şərh 2 400. İcmal hər səhifədə 8 sorğu edir. |
| Tam dəst `python -m pytest -q` | `2427 passed, 2 skipped, 4 warnings in 1170.02s (0:19:30)`, çıxış kodu 0. Vaxt qoruyucusu düşmədi, təkrar lazım olmadı. Maşında başqa build-lər də işləyirdi, ona görə vaxt 815 s-dən uzundur. Atlananlar SEB vektorlarıdır (sahibin faylı). Xəbərdarlıqlar `fork()` DeprecationWarning-dir, proqramdan kənardır. Playwright quraşdırılıb: e2e və a11y testləri işlədi. `a18aaf7`-dən 3 test çoxdur: Q-4/Q-5 ölçüsü, Q-4 eni boyu sürüşmə və redaktorun eni boyu sürüşmə (`test_syllabus_pages`). |

## 3. Brauzer gəzintisi: Q-3, Q-4, Q-5 və redaktor

### Necə aparıldı

- `git archive HEAD` → `scratchpad/syllabus-accfix2/acc3/arch`. Hər dil üçün təzə `ZEKA_DATA`, `--reset`, port 5494, `ZEKA_JOBS=0`. Batch job `service.drafts_work` birbaşa çağırıldı.
- Skript bu qəbulun özününküdür (`acc3/tools/walk.js`). Playwright Chromium. 1440×900 və 390×844 (mobil, 2x). Redaktor üçün 1024×768 də.
- Avtomatik yoxlamalar: JS xətası, 5xx, səhifənin yana sürüşməsi, axe (WCAG 2.2 AA, açıq və tünd tema).
- Ölçmələr: qeyd formasında iki sahənin yuxarı kənarı, ekrandakı hər «·» (iki üsulla), kartdan çıxan element, sıxılan sahə. Eni boyu sürüşmə: oxu ekranı 320–1440 px hər 4 px, redaktor 320–1440 px hər 4 px və 1472–2560 px hər 32 px.
- Ekran şəkillərinə baxıldı (`acc3/shots/{az,en,ru}`).
- Hazırlıq (hər dildə): ELM-2105 üçün v1 dərc olundu, v2 dərc olundu (qüvvədədir), v3 qaralamadır. nigar formadan şərh yazdı, kafedra API ilə «Ədəbiyyat»a şərh yazdı. Sonda v3 təqdim olundu.

### Avtomatik nəticə

| Dil | JS xətası | 5xx | Yana sürüşmə | axe: oxu ekranı (1440, 390, açıq və tünd) | axe: redaktor (1440, 1024, 390, açıq və tünd) | axe: bildirişlər, icmal, qərar pəncərəsi |
|---|---|---|---|---|---|---|
| az | 0 | 0 | 0 | 0 | 0 | 0 |
| en | 0 | 0 | 0 | 0 | 0 | 0 |
| ru | 0 | 0 | 0 | 0 | 1 dəfə 2 node (keçici, aşağıda) | 0 |

ru-da redaktor 1440 px tünd temada bir dəfə `color-contrast` verdi: «Bu səhifədə yenisiniz?» ipucu və onun «Başla» düyməsi. İpucu görünəndə `fadeIn` ilə açılır, axe onu yarımşəffaf anda ölçüb. Eyni ekran beş dəfə 450–6000 ms gözləmə ilə yoxlandı: pozuntu 0. Bu ipucu ortaq komponentdir (`tour.js`), sillabusa aid deyil.

### Q-3: görülən

| Addım | Görülən |
|---|---|
| Baza | `forma3_imports` boşdur (0 sətir), hər üç dildə. |
| tedris, yaz semestri 2027-Y, 1440 px | «Layihələri hazırla» cavabı `{6,0,6,0}`. Toast: «Əvvəlki sillabusu, materialı və təsviri olmayan fənlər: 6. Onlar üçün layihə hazırlanmayacaq…». en və ru tərcümə olunub. Job: `drafts 0`. |
| İdxal yolu | QI-301 yaradıldı, 30 saatlıq bölmə ilə. `service.queue_drafts` ilə növbəyə düşdü, `importer.py:789` kimi. Job: `drafts 0`. |
| rauf-un bildirişləri, 1440 və 390 px | İki «Sillabus üçün məzmun lazımdır»: ELM-2206 (icmal batch-ı) və QI-301 (idxal yolu). Mətn: «{fənn}: layihə üçün mühazirə materiallarını yükləyin və ya fənnin təsvirini yazın.» |
| en | «Syllabus content needed», «… upload the lecture materials or write the course description to get a draft.» |
| ru | «Для силлабуса нужно содержание», «… чтобы получить проект, загрузите материалы лекций или напишите описание дисциплины.» |
| Bazadakı mətn | Hər bildirişin `body`-sində üç dil var. Heç biri Forma №3-ü və idxalı adlandırmır. İki tetik eyni mətni yazır və hər ikisi üçün doğrudur. |
| Səhifə | 1440 və 390 px-də yana sürüşmə 0, axe 0. |

### Q-4: görülən

- Oxu ekranı ELM-2105: nigar, kafedra və tedris. v1, v2 və v3. 1440 və 390 px, açıq və tünd tema.
- 1440 px, az: «Bölmə» (155 px) və «Bənd» (163 px) yan-yanadır. Sahələrin yuxarısı bərabərdir (fərq 0 px).
- 1440 px, en və ru: dar yan kartda «Bənd» «Bölmə»nin altına keçir (77–78 px aşağı), eni 328 px-dir.
- 390 px: üç dildə «Bənd» altdadır, eni 324 px-dir.
- Etiketlər bir sətirdir: «Bənd (istəyə görə)», «Item (optional)», «Пункт (по желанию)».
- İpucu tamdır və öz sahəsinin altındadır: «Məsələn: N2, həftə 3», «For example: N2, week 3», «Например: N2, неделя 3».
- Eni boyu (320–1440 px, 281 en): yan-yana olan enlər az 151, en 142, ru 134. Hamısında yuxarılar bərabərdir. «Bənd» heç vaxt 150 px-dən dar deyil. Yana sürüşmə 0.
- Forma işləyir: nigar «Təlim nəticələri», «N2, həftə 3» ilə şərh yazdı. Toast: «Şərh yazıldı: müəllimə bildiriş göndərildi» (en «Comment added: the teacher has been notified», ru «Комментарий добавлен: преподавателю отправлено уведомление»).

### Q-5: görülən

- Versiya sətri, v1: «Versiya 1 · 20.12.2026 [Dərc olunub] · Qüvvədə olan versiya: 2 · Doğrulama kodu: …». en: «Version 1 · 20/12/2026 Published · Version in force: 2 · Verification code: …». ru: «Версия 1 · 20.12.2026 Опубликовано · Действующая версия: 2 · Код проверки: …».
- 390 px-də sətir iki sətrə bölünür. «·» əvvəlki sətrin sonunda qalır. Növbəti sətir sözlə başlayır (ru: «версия: 2 · Код проверки…»).
- Ekrandakı bütün «·» ölçüldü: bir görünüşdə 30–34. Üç rol, üç versiya, 1440 və 390 px, az/en/ru. Sətir başında «·» yoxdur.
- Eni boyu (320–1440 px, hər 4 px): interfeysin ayırıcısı heç bir endə sətir başlamır.
- Qərar pəncərəsi (kafedra, v3 təqdim olunub): 23 «·», heç biri sətir başlamır. 1440 və 390 px, axe 0.
- Sətir başlayan «·» yalnız məzmunun öz mətnində var: plan mövzusundakı vurma işarəsi («P = U · I») və ədəbiyyat adındakı «… · Ch. 15 …». Bu, müəllifin yazdığı mətndir. Müşahidələrə bax.

### Redaktor (`db03916`): görülən

- rauf ELM-2105-i açır: v3 təqdim olunub, «Ədəbiyyat»da açıq şərh var (nişan 1).
- Eni boyu, 316 en: səhifə yana sürüşmür, heç nə kartdan çıxmır. Sahə və ikon düyməsi sıxılmır (`db03916`-nın ölçüsü). 1024×768 də daxildir.
- axe: 1440, 1024 və 390 px, açıq və tünd tema. Pozuntu 0 (ru-dakı keçici hal yuxarıda).
- Amma: «Versiyalar» kartı sıxılır. Bu, yeni qüsurdur (Q-6, aşağıda).

Boş hal, dörd hal, üç dildə:

| Hal | Görülən (az) |
|---|---|
| Yeni fənn, material yoxdur, bölmə yoxdur (QE-401) | «…Layihə planın həftələrini və qiymətləndirməni qurur…». Forma №3 yoxdur. |
| Yeni fənn, material var, bölmə yoxdur (QE-402) | ««Layihə hazırla» materiallarınızdan ilkin variant qurur.» Forma №3 yoxdur. |
| ELM-2206, bölmələr var, material yoxdur | «…qiymətləndirməni və Forma №3-ün saatlarını qurur…» |
| ELM-2206, material əlavə olundu | ««Layihə hazırla» materiallarınızdan və Forma №3-dən ilkin variant qurur.» |

- en: «…from your materials.», «…from your materials and Form No. 3.», «…the hours from Form No. 3…». ru: «…по вашим материалам.», «…по вашим материалам и Форме № 3.», «…часы из Формы №3…».
- 390 px-də boş hal: yana sürüşmə 0, axe 0.

### İcmal batch-dan sonra

- tedris, yaz semestri: «Hamısı 7», «Sillabus yoxdur 1», «Məzmun gözlənilir 6». en: «All 7», «No syllabus 1», «Awaiting content 6». ru: «Все 7», «Силлабуса нет 1», «Ожидается содержание 6».
- 1440 və 390 px, açıq və tünd: axe 0, yana sürüşmə 0.

### Tam axın (`829f43f`-də, təkrarlanmadı)

`d7e025d`, `3278d82` və `db03916` yalnız bildirişin mətnini, qeyd formasını, oxu ekranının ayırıcılarını və redaktorun yan sütununu dəyişdi. Ona görə ELM-2105-in tam axını təkrarlanmadı. Toxunulan ekranlar yuxarıda yoxlandı. `829f43f`-də hər dildə 76 ekran yoxlanmışdı: JS xətası, 5xx, 4xx, daşma və tərcüməsiz UI sətri 0 idi. Addımlar:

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

- **Q-1 (bağlandı, `a18aaf7`).** Batch nə edəcəyini deyir, layihə vəd etmir, başladana nəticəni bildirir. Məzmunu olmayan fənn «Məzmun gözlənilir» olur və təkrar növbəyə düşmür.
- **Q-2 (bağlandı, `a18aaf7`).** Qeydin nümunəsi tam görünən ipucu sətridir, az/en/ru, 1440 və 390 px.
- **Q-3 (bağlandı, `d7e025d`).** Bildirişin ilk cümləsi çıxarıldı (`tools/i18n.py rename`). Mətn indi yalnız layihə üçün lazım olanı deyir və idxal, icmal batch-ı üçün eynidir. Test: `test_syllabus_drafts.py` hər iki yolda üç dilin mətnini yoxlayır. Bu qəbulda: demoda iki tetik (yuxarıda) və prod-da PS-102.
- **Q-4 (bağlandı, `d7e025d` və `3278d82`).** Qeyd formasının sırası yuxarıya düzülür və sətrə keçir (`.row.wrap.top`). «Bənd» ən azı 10rem-dir və ya öz sətrinə keçir. Yan-yana olanda iki sahənin yuxarısı bərabərdir. `d7e025d`-nin şəbəkəsi ru 984–1112 px-də sahəni 26 px-ə sıxırdı. `3278d82` bunu düzəltdi və eni boyu test əlavə etdi. Bu qəbulda: yuxarıdakı ölçü, 320–1440 px.
- **Q-5 (bağlandı, `d7e025d`).** Oxu ekranında ayırıcı əvvəlki mətnə bölünməz boşluqla yapışır (`SEP`). Versiya sətri adi mətndir. Bu qəbulda: oxu ekranında və qərar pəncərəsində interfeysin heç bir «·»-sı sətir başlamır.
- **Redaktorun yana sürüşməsi (bağlandı, `db03916`).** Müstəqil yoxlama `3278d82`-də tapmışdı: az 984–1072 px, ru 984–1152 px. «Ədəbiyyat» başlığı, iş yükü, mənbə və prerekvizit sətri artıq sətrə keçir. Boş hal Forma №3-ü yalnız saatları idxal olunmuş fəndə adlandırır. Bu qəbulda: yuxarıdakı ölçü, 320–2560 px.
- **Q-6 (kosmetik, açıq, yeni).** «Versiyalar» kartında versiyanın mətn sütunu sıxılır. Bu sütun «Versiya N» və «tarix · müəllif» sətridir (`.list-item .grow`).
  - Görünüş: sütun 5–28 px-dir, mətn isə 59–66 px istəyir. Tarix status nişanının altına düşür, məs. «20.12.[Dərc olunub]». «·» öz sətrində tək qalır. «Rauf» və «Əliyev» ayrı sətirlərdədir. Ekran şəkilləri: `acc3/shots/az/editor-versions-{1440,1024,390}.png`, `acc3/shots/ru/editor-versions-1440.png`, `acc3/shots/az/read-versions-1024.png`, `acc3/shots/ru/read-versions-1100.png`.
  - Redaktor (`/teacher/syllabus`, `syllabus.js` təxminən 430–434-cü sətirlər): sətirdə nişan, «Fərq» və «Bundan davam et» var. 1440, 1024 və 390 px-də görünür. az: v2 və v3. en: v1 (1440 və 390 px). ru: v1 (1440 və 390 px), v3 (1024 px).
  - Oxu ekranı (`/syllabi/course/{id}`, təxminən 807–811-ci sətirlər): az 984–1132 px, en 320–1232 px arası 65 en, ru 320–1272 px arası 78 en. Düz 1440 və 390 px-də görünmür.
  - Eyni sıxılma redaktorun «Rəy şərhləri» kartında da var, daha yüngül: 984–1064 px-də 64 px sütun, 78–80 px mətn.
  - Səbəb: `.grow` `flex: 1; min-width: 0`-dır, əsası 0-dır. Ona görə `flex-wrap` nişanı və düymələri alt sətrə keçirmir, mətn sütunu daralır. Redaktorun versiya sətri tarixlə müəllifi adi « · » ilə birləşdirir (431-ci sətir), `SEP` ilə yox. Ona görə «·» sətir başlaya bilir.
  - Proqramdan əvvəl də var idi (`112b8ba`, `0d14aa6f`, 2026-11-23/24). Redaktorun eni boyu testi bunu tutmur, çünki heç nə kartdan çıxmır. Mətn sütunun içində daşır.
  - Təklif: mətn sütununa əsas vermək (məs. `flex: 1 1 8rem`), nişan və düymələr alt sətrə keçsin. Redaktorun sətrində `SEP` işlətmək. Eni boyu testlərə `.list-item .grow`-un daşmasını əlavə etmək (`scrollWidth > clientWidth`), az/en/ru.
  - Düzəliş (2026-12-20, qəbuldan sonra; gəzinti təkrarlanmayıb). Versiyanın və qeydin sırası `.syl-li`-dir: sıra sətrə keçir, mətn sütunu `flex: 1 1 8rem`-dir. Yer çatmayanda nişan və düymələr mətnin altına keçir. Redaktorun versiya sətri `SEP` işlədir. Test: `test_syllabus_pages::test_a_version_s_or_a_note_s_row_never_squeezes_its_text`. O, oxu ekranında 1440 və 390 px-də, oxu ekranının və redaktorun 320–1440 px eni boyu (8 px addımla, redaktorda 390 px də) yoxlayır: heç bir `.list-item > .grow` daşmır, mətni nişanın və ya düymənin altına düşmür. az/en/ru. Redaktorda v3 qaralamadır, sətirdə nişan, «Fərq» və «Bundan davam et» var. Düzəlişdən əvvəl bu test az-da 93 endə düşürdü (oxu ekranı və redaktor birlikdə).
  - Təkrar yoxlama (2026-12-20, `31e0811`-dən sonra). Redaktorun prerekvizit axtarışının nəticə sırası (`#pre-list`, «kod · ad» və «Əlavə et») eyni səbəblə sıxılırdı. «Ko» ilə 984–1160 px-də sütun 58–94 px idi, mətn 118 px. Mətn düymənin altına düşürdü, «·» tək qalırdı (az, en, ru). Bu sıra da `.syl-li`-dir, kodla adı `SEP` birləşdirir. Redaktorun eni boyu testi indi «Ko» yazır, nəticə sıraları da ölçülür. Test həmin sıranın köhnə halında az-da 984 px-də düşür. Köçürmə dialoqunun sırası ölçülmədi: ELM-2105-in köçürmə mənbəyi yoxdur. O dialoq ekranın enindədir, yan sütunda deyil.

Bu qəbuldan əvvəlki düzəliş tarixçəsi qısaca:

- `d7e025d`: Q-3 (mətn), Q-4 (şəbəkə), Q-5 (`SEP`). Müstəqil yoxlama Q-4-ün şəbəkəsinin sətrə keçmədiyini tapdı: ru 984–1112 px-də sahə 26 px idi, səhifə yana sürüşürdü.
- `3278d82`: Q-4 sıra ilə düzəldi. `.card-h.wrap` həqiqətən sətrə keçir. «Şərh yaz» dar kartda iki sətrə keçir. Müstəqil yoxlama redaktorda yana sürüşmə tapdı (düzəlişlərdən əvvəl də var idi).
- `db03916`: redaktorun yan sütunu və boş halın mətni. Müstəqil yoxlama bu commit-də problem tapmadı.

### Müşahidələr (qüsur sayılmadı)

- Oxu ekranında məzmunun öz «·»-sı bəzi enlərdə sətir başlayır. Bunlar plan mövzularındakı vurma işarəsidir («P = U · I = I² · R», «τ = R · C») və bir ədəbiyyat adındakı ayırıcıdır («… Ch. 10 Direct-Current Circuits · Ch. 15 …»). Mətn müəllifindir və yazıldığı kimi göstərilir. 1440 və 390 px-də sətir başlamır. Sahib düsturların sətir boyu bölünməməsini istəyirsə, bu ayrıca işdir.
- ru-da «Форма №3» iki cür yazılır: 6 ui və 9 server sətrində «№3», 10 ui və 11 server sətrində «№ 3». Lüğət (`i18n/BRIEF.md:92`) «Форма №3» deyir. Redaktorun boş halında hər ikisi görünür: «часы из Формы №3» və «по вашим материалам и Форме № 3». Fərq noyabrdan qalır və bütün məhsuldadır (cədvəl, saat hesabatı, Forma №3 idxalı). Bu proqramın dəyişikliyi deyil.
- ru redaktorunda 1440 px tünd temada bir dəfə keçici `color-contrast` oldu: «Bu səhifədə yenisiniz?» ipucunun açılma animasiyası. Beş təkrarda yoxdur.
- Batch bildirişində semestrin adı en və ru-da da yazıldığı kimidir: «2026/2027 tədris ili · yaz semestri: drafts prepared: 0». Bu, adlar üçün qəbul olunmuş qaydadır (`Lit`).
- Generatorun mətni S13-ün qəbul şərtlərini ödəyir. Plan bəndi 17-nin hamısı düzəlib: düstur çərçivəsi, mövzu prefiksi, təsvirə yapışan cümlə, «Saxladıqdan sonra», «Yeni layihə», «Cədvəlim» mətni və həftə günü. Nəticə cümlələri qaydalı şablon olaraq qalır, məs. «Sinusoidal cərəyan dövrələri üzrə alınan nəticələri yoxlayır». İngilis dili fənnində də belədir: ««Describing components and functions» mövzusunu izah edir». N1/N3 və N2/N4 eyni mövzuya düşür. Müəllim redaktə edir, amma sahib bunu «qalan şablon ifadəsi» sayırsa, açıq qalır.
- Sillabus ekranlarında, bildirişlərdə və yoxlama səhifəsində fənn, kafedra və semestr adları yazıldığı kimidir (`raw_i18n`, `Lit`, `810d54e`-dən gələn qayda). Demonun öz fənn səhifəsi isə məzmun kataloqundan tərcümə edir: «Theory of electric circuits». Bu, demo məzmununa xas fərqdir. Prod-da adlar reyestrdən gəlir.
- Çap rəsmi sənəddir, etiketləri Azərbaycan dilindədir (C8). Yoxlama səhifəsində universitetin adı tenant ayarından yazıldığı kimi gəlir, sənəd yoxlamasında olduğu kimi.

## 4. Prod smoke

Təzə `ZEKA_DATA`, `ZEKA_MODE=prod`, `ZEKA_PROXY_HOPS=1`, `--public-url https://zeka.example.test`, port 5495. Cookie əl ilə göndərildi, çünki prod cookie `Secure`-dur. Q-3 server davranışını dəyişdi, ona görə əvvəlki skriptə 5 yoxlama əlavə olundu (`acc3/tools/prodsmoke.py`).

- `manage.py migrate`: çıxış kodu 0. 0251, 0252, 0253 və 0255 tətbiq olundu. `status`: pending `-`, dəyişmiş checksum yoxdur.
- `manage.py create-admin --username boss`: «created administrator boss (id 1)», müvəqqəti parol çap olundu.
- 41 yoxlama keçdi, 0 düşdü. Əvvəlki 36 yoxlama eynidir:
  - admin parolu dəyişir və ikinci addımı qoşur. `/api/auth/demo` 404 qaytarır.
  - Fakültə, kafedra, semestr, 4 şəxs, fənn və yazılış yaradılır. Hər şəxs müvəqqəti parolla daxil olur, parolu dəyişir. İşçilər TOTP qoşur.
  - Materialsız layihə nəticə uydurmur. Müəllif təsdiq edə bilmir: 403. Cross-site təsdiq 403-dür. Kafedra protokolla təsdiq edir, tədris dərc edir: 200.
  - Çapda «Elektron imza ilə təsdiqlənməyib» var, «DEMO» yoxdur. QR ünvanı `https://zeka.example.test/verify/syllabus/…`-dur. Yoxlama səhifəsi 200, mətn və şəxs yoxdur. Naməlum kod 404-dür. Ana səhifədə DEMO yoxdur.
  - Batch: PS-102 kataloqdan, məzmunsuz. PS-103-ə mühazirə yükləndi. Cavab `{queued 2, drafts 1, content 1, unchanged 0}`. Job-dan əvvəl təkrar `{0,0,0,0}`. `manage.py jobs run`: `syllabus.drafts: ok`, `drafts 1`. İcmal: PS-101 `published`, PS-102 `content`, PS-103 `draft`. tedris1 bir nəticə bildirişi aldı. Təkrar batch-lar `{0,0,0,1}`, yeni bildiriş yoxdur. Tələbə batch başlada bilmir: 403.
- Q-3-ün yeni yoxlamaları (5):
  - `forma3_imports` boşdur (0).
  - PS-102-nin bildirişi, az: «PS-102 · Məzmunsuz fənn: layihə üçün mühazirə materiallarını yükləyin və ya fənnin təsvirini yazın.»
  - en (`X-Lang: en`): «… upload the lecture materials or write the course description to get a draft.»
  - ru: «… чтобы получить проект, загрузите материалы лекций или напишите описание дисциплины.»
  - Heç bir dildə «Forma», «Form No», «Форм», «idxal», «import», «импорт» yoxdur.
- `manage.py jobs status`-da `syllabus.drafts` var. `jobs check`: `seal ok`, `jobs ok`, `disk ok`. Yeganə problem `backup`-dır (nüsxə qurulmayıb), mühit səbəbidir.

## 5. Təhlükəsizlik düzəlişləri

`security-amendments.md`-dəki SA-1–SA-18 və rəydən gələn SEC-SYL-1-in hər birinin testi var. `829f43f`-də hədəfli dəst `444 passed in 259.63s` idi. Bu dəfə hədəfli dəst ayrıca işlədilmədi: bütün bu testlər `db03916`-da tam dəstin içində keçdi. Dəstə daxil olan fayllar: `test_syllabus_*.py` (13 fayl), `test_syllabus_validation`, `test_syllabus_scope`, `test_authz_matrix`, `test_layers`, `test_schema_migrations`, `test_ops_alerts`, `test_privacy`, `test_frameworks`, `test_query_plans`, `test_a11y`. Bu dövrün testləri də keçdi: `test_syllabus_drafts` (Q-3, hər iki yol, üç dil), `test_syllabus_pages::test_the_note_form_s_fields_line_up_and_no_line_of_the_read_screen_starts_with_a_separator`, `::test_the_note_form_never_squeezes_the_item_field_at_any_width`, `::test_the_editor_never_scrolls_sideways_or_squeezes_a_field_at_any_width`.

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

Bu qəbulda canlı da görüldü (prod): müəllif təsdiq edə bilmir, cross-site 403-dür, yoxlama səhifəsi yalnız metadata göstərir, tələbə batch başlada bilmir. Bildirişlərdə DEMO yoxdur.

## Yoxlanmayan və qalan risk

- Q-6 düzəldilməyib. Bu tapşırıq yalnız qəbuldur.
- Gəzintinin skriptləri, nəticələri və ekran şəkilləri `scratchpad/syllabus-accfix2/acc3`-dədir, repoya yazılmayıb. Konteyner dəyişsə itəcək.
- ELM-2105-in tam axını bu dəfə təkrarlanmadı (`829f43f`-dəki nəticəyə güvənilir). Bu dövrün commit-ləri yalnız yuxarıda yoxlanan ekranları dəyişdi.
- Q-3-ün idxal yolu `service.queue_drafts` ilə yoxlandı, `importer.py` kimi. Real Forma №3 faylı brauzerdən yüklənmədi. Faylla yol `test_syllabus_drafts`-dadır.
- Batch job gəzintidə birbaşa çağırıldı. Prod-da `manage.py jobs run` ilə işlədi. 30 saniyəlik runner dövrü yoxlanmadı.
- Prod smoke loopback-də, TLS və Caddy olmadan aparıldı. SMTP yoxdur, e-poçt göndərilmədi.
- Demo bir fakültəlidir. Çoxfakültəli əhatəni yalnız testlər yoxlayır.
- Tam dəst eyni maşında başqa build-lərlə eyni vaxtda işlədi. Vaxt qoruyucusu düşmədi.
- Ölçmələr Chromium-dadır. Firefox və Safari yoxlanmadı.
