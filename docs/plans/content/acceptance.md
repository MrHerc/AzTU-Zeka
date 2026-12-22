# Müəllimin məzmun köməkçisi (Task 53): yekun qəbul

Budaq: `claude/tender-meitner-avsvvh-content`. Plan: `final-plan.md`. Təhlükəsizlik düzəlişləri: `security-amendments.md`.

## 0. Yekun qəbul (2026-12-22, rəydən sonra)

Yoxlanan kod: `d01e045` və bu qəbulun görünüş düzəlişləri (`ab12b55`).

**Hökm: FAIL. Bir açıq funksional qüsur var (ACC-C-1, aşağı dərəcəli, klaviatura əlçatanlığı).** Təhlükəsizlik qüsuru
tapılmadı. Qalan bütün bəndlər keçir. Tam test dəsti bu sənədin commit-i üzərindəki GitHub Actions «CI» qaçışıdır.

### Açıq qüsur

**Yenilənmə: ACC-C-1 `main` ilə birləşmədə düzəldi** (`core.js` `modal()`; test: `test_another_window_s_save_is_a_choice` və
`test_the_page_waits_for_a_draft_and_a_deleted_section_comes_back`). Açıq qüsur qalmadı.

**ACC-C-1. İki dialoq bağlananda klaviatura fokusu itir.** Redaktorda «Müqayisə et» və «Materialdan qaralama» (hesabat)
dialoqları bağlandıqda fokus açan düyməyə yox, `<body>`-yə düşür: 1440 və 390 px-də, həm «Bağla», həm Escape ilə.
Telefonda «Versiyalar» paneli bundan sonra Escape ilə bağlanmır, yalnız öz düyməsi ilə bağlanır. WCAG 2.4.3.
Səbəb: `teaching-doc-editor.js` `act()` sorğu zamanı iş sahəsini `inert` edir, dialoq isə sorğunun içində açılır. Ona görə
`core.js` `modal()` açan element kimi `<body>`-ni yadda saxlayır. Səhifənin digər altı dialoqu (titul, tapşırıq, suallar, dərcdən
çıxarma, versiyaya qayıtma, silmə) fokusu düzgün qaytarır.
Təklif: `modal()` fokusu öz sahəsinə keçirəndə (60 ms-lik taymer) açan element `<body>`-dirsə, həmin andakı aktiv elementi
yadda saxlasın, çünki `act()` fokusu düyməyə artıq qaytarıb. Test: `tests/e2e/content.js`, iki dialoq, Escape və «Bağla».

### Yoxlamalar

| Yoxlama | Nəticə |
|---|---|
| `ruff check .`, `mypy`, `node --check` | təmizdir (184 fayl) |
| `tools/i18n.py stats` / `lint` | en və ru 100 % (ui 4086, server 2018, content 1520) / 73 tapıntı, hamısı əvvəldən məlumdur |
| `test_authz_matrix.py` | keçir, 485 marşrut |
| `tools/queryplan.py --dataset university` | çıxış kodu 0; skan yalnız `leader` ssenarisindədir (köhnə, yaddaşda saxlanan sorğular), `content`-də yoxdur |
| `tools/eval_content.py`, `tools/eval_tutor.py` | PASS, PASS |
| Təhlükəsizlik düzəlişləri SA-C01…SA-C45 | hər birinin testi var; testləri olan fayllar 183 + 159 test, hamısı keçdi |
| Prod (`ZEKA_MODE=prod`, boş baza, `manage.py create-admin`) | server qalxır; `/api/auth/demo` 404; girişsiz marşrutlar 401; sənəd, sillabus, fənn 0; admin müvəqqəti parolla girir və ikinci faktoru qurana qədər 403 alır |

### Brauzer gəzintisi (ELM-2105, Rauf Əliyev)

ELM-2105-in demoda sillabusu yoxdur (bilərəkdən). Əvvəlcə o, məhsulun öz axını ilə dərc olundu: köməkçinin layihəsi, kafedra
təsdiqi, tədris hissəsinin icazəli dərci. Sonra altı qaçış getdi: az, en, ru × 1440, 390 px, hərəsi təzə nüsxədə, hərəsi 35 qeyd.
JavaScript xətası, gözlənilməz 4xx/5xx, üfüqi sürüşmə: 0.

| Addım | Nəticə (altı qaçışda eyni) |
|---|---|
| 3-cü həftənin lab işi, oflayn qaralama | 10 bölmə, 9 istinadlı blok, istinadsız material bloku 0 |
| Dürüst boşluq | 3: avadanlıq, təhlükəsizlik, işin gedişi («materialda yoxdur: müəllim yazmalıdır»); təqdimat bağlıdır |
| Redaktə, versiya, müqayisə | əlavə olunan mətn fərqdə görünür |
| Təqdim, müdirin bölmə qeydi, qaytarma, həll, təkrar təqdim, təsdiq (protokol № 12), dərc | keçir |
| Tələbə Aysel | sənəd materiallardadır, rəsmi görünüş açılır, tutor ondan sitat gətirir |
| Çap | titul, protokol, il, mündəricat, nömrəli bölmələr, ədəbiyyat, köməkçi haqqında qeyd; A4-də 5 səhifə |
| Tapşırığa bağlama | qaralama tapşırıq, rubrika 10 baldan 5-ə uyğunlaşdı (2 + 1,5 + 0,5 + 1); tələbə dərcə qədər 404 alır |
| Test studiyası | 5 qaralama sual |
| 3-cü həftənin konspekti; metodik vəsait (3–4-cü həftələr) | 6 və 15 istinadlı blok, istinadsız 0 |
| Başqa fənnin müəllimi (Leyla) | sənədlər, qeydlər, mənbə axtarışı, çap, fənn: 404, JSON cavabı olmayan id ilə bayt-bayt eyni |
| Dekanlıq, rəhbərlik, admin, tədris hissəsi | 403 |

### Bu qəbulda düzəldilən görünüş qüsurları (testləri ilə)

1. «LAYİHƏ» möhürlü çapda titul A4-ə sığmırdı və ardınca boş səhifə çıxırdı (`test_content_print.py`, brauzer).
2. Protokol yoxdursa şəhər səhifənin aşağısında deyildi (eyni test).
3. Müəllim il yazmayıbsa titulda il yox idi; indi mətnin öz ili çıxır. Bir müəllif «Müəlliflər» adlanırdı.
4. Mənbə sətri materialın adını iki dəfə yazırdı (`test_teaching_doc_view.py`).

### Təklif (qüsur deyil)

Lab işini tapşırığa bağlayanda komponent siyahısı birinci sətirdə («Sərbəst iş 1») durur. «Laboratoriya» komponenti hazır seçilsə,
səhv seçim azalar.

### Yoxlanmayan və qalan risk

Real model, Safari, Firefox və ekran oxuyucusu yoxlanmayıb. Titulun rəsmi forması və xarici xidmət haqqında təsdiq mətni
universitetlə razılaşdırılmayıb. Ekran şəkillərinin bir hissəsinə gözlə baxılıb.

---

Aşağıdakı bölmələr rəydən əvvəlki qəbuldur (`57f39a0`); rəqəmləri o vəziyyətə aiddir.

**O vaxtkı hökm: yerli yoxlamalar keçir, açıq funksional qüsur yoxdur.** Tam test dəsti yerli maşında işlədilməyib: onu bu
commit üzərində GitHub Actions «CI» (12 iş) işlədir. CI yaşıl deyilsə, bu qəbul etibarsızdır.

İlk CI qaçışında (`57f39a0`) bir test düşdü: `test_tenant_settings.py` bütün fənlərin yeni davamiyyət həddini götürməsini
gözləyirdi. Demoda FİZ-1103-ün artıq dərc olunmuş sillabusu var və fənn onun həddini (25 %) saxlayır. Bu, düzgün
davranışdır. Test indi hər iki halı yoxlayır.

## 1. Yoxlamalar

| Yoxlama | Nəticə |
|---|---|
| `ruff check .` | təmizdir |
| `mypy` | 184 fayl, xəta yoxdur |
| `node --check` (`frontend/js`, `tests/e2e`) | xəta yoxdur |
| `tools/i18n.py stats` | en və ru: ui 4079/4079, server 2011/2011, content 1520/1520 |
| `tools/i18n.py lint` | 72 tapıntı: hamısı əvvəldən məlumdur (rəsmi sənədlər Azərbaycan dilindədir) |
| `test_authz_matrix.py` | 484 marşrut, fərq yoxdur |
| `tools/eval_content.py tests/eval/content_az.jsonl` | PASS. Söz-söz köçürmə 0, istinadsız blok 0, kənar mənbə 0 |
| `tools/eval_tutor.py tests/eval/tutor_az.jsonl` | PASS. Dörd nöqsan (az-15, az-32, en-5, en-7) bazadakı ilə eynidir. Uydurma cavab 0, Sokratik sızma 0 |
| `tools/queryplan.py --dataset university` | çıxış kodu 0. 2 005 sənəd, 20 008 versiya. `content` ssenarisində tam skan yoxdur. Növbənin hər səhifəsi 6 sorğudur |
| Məzmun testləri, demo, təhlükəsizlik, matris | 218 keçdi |
| `tests/unit`, `tests/migration`, `test_a11y.py`, `test_privacy.py`, `test_syllabus_review.py`, `test_demo_reset.py`, `test_modes.py` | 1686 keçdi, 2 keçildi, 1 düşdü: `test_queryplan_steps.py` yeni `content` ssenarisini tanımırdı. Test genişləndirildi və tək işlədildi: keçdi |

## 2. Brauzer gəzintisi

Skript: `tests/e2e/content_walk.js` (`base dil en qovluq`). Hər qaçış təzə demo bazasında gedib. Üç dil (az, en, ru) və
iki en (1440, 390 px): altı qaçış, hər birində 24 addım, hər addımda ekran şəkli. Altısı da tam keçdi. JavaScript
xətası, gözlənilməz 4xx/5xx və üfüqi sürüşmə olmadı.

| Addım | Nəticə (altı qaçışda eyni) |
|---|---|
| Müəllim fənni açır və yeni laboratoriya işi yaradır | fənndə 3 demo sənədi var, yenisi yaranır |
| Oflayn qaralama | nəzəri hissədə 5 istinad |
| Boşluqları yazır, blokları təsdiqləyir | 3 boşluq yazıldı, 15 blok təsdiqləndi |
| Düstur və şəkil əlavə edir | kəsr MathML kimi görünür, şəkil açılır |
| Yoxlama siyahısı | məqsəd yazılana qədər 1 problem qalır, sonra təqdim etmək olur |
| Təqdim edir; müdir növbədə görür, qeyd yazır, qaytarır | növbədə 2 sənəd (biri demonundur) |
| Müəllim düzəldir, yenidən təqdim edir; müdir versiyaları müqayisə edir | əlavə olunan mətn görünür |
| Müdir protokolla təsdiqləyir, müəllim dərc edir | çapda protokol № 7 var |
| Tələbə oxuyur və çap edir | 1 şəkil, 6 düstur, titul, mündəricat, mənbələr, avtomatik köməkçi haqqında qeyd |
| Tutor sualına cavab | sənəddən sitat gətirir |
| Müəllim tapşırığa bağlayır, sualları test studiyasına göndərir | tapşırıq qaralama qalır |
| Dərcdən çıxarır | tələbə 404 alır |

en və ru ekranlarında qalan Azərbaycan mətnləri adlardır, sənədin öz mətnidir və rəsmi çapın etiketləridir. Ekran
şəkillərinin hamısı saxlanıb, amma gözlə yalnız bir hissəsinə baxılıb (üç dildən, hər iki endən) və çapın 6
səhifəsinə.

## 3. Prod

`tests/integration/test_content_prod.py`: `ZEKA_MODE=prod`-da tam axın parolla keçir. Xarici model çağırılmır, demo
marşrutu yoxdur, çapda «DEMO» yoxdur. Boş prod bazasında sənəd və demo sillabusu yoxdur (`test_modes.py`).

## 4. Bu paketin təhlükəsizlik düzəlişləri

| Id | Harada yoxlanır |
|---|---|
| SA-C12, SA-C31, SA-C45 | `test_content_prod.py`, `test_content_flow.py`, `test_modes.py` |
| SA-C43 | `test_content_docs.py`, `test_privacy.py` |
| SA-C44 | `tests/load/test_query_plans.py` |

## 5. Miqyas ölçüsündə iki rəqəm

- Mənbə axtarışı universitet dəstində 774 ms çəkdi. Səbəb: bu dəstdə bir fəndə 10 000 tələbə var və hər ad mətndə
  axtarılır (SA-C27). Ayrı ölçüdə 120 tələbənin adları ilə bu hissə təxminən 7 ms çəkir.
- Dərc eyni fəndə 119 ms çəkdi: hər tələbəyə bir bildiriş yazılır.

## 6. Gəzintidə tapılan və düzəldilən qüsurlar

1. Müqayisə «əlavə olunub» yazırdı, amma əlavə olunan mətni göstərmirdi. İndi göstərir, silinəni də.
2. Müəllimin boşluğa yazdığı mətn müdirə «Materialdan» nişanı ilə görünürdü. İndi müəllimin öz mətnidir.
3. Dərcdən çıxarılmış sənəddə çoxdan həll olunmuş «qaytarılıb» xəbərdarlığı yenidən çıxırdı. İndi çıxmır.
4. Fənnin adı en və ru səhifələrində tərcümə olunmurdu. İndi olunur.
5. Tələbənin telefonunda materialın adı dar sütuna sıxılırdı. İndi düymələr adın altına keçir.

## 7. Qeydlər

- Bir fəndə dərc olunan material bütün fənlərin axtarış çəkisini dəyişir, deməli, tutorun «mənbə yoxdur» həddini də.
  Bu, proqramdan əvvəl də belə idi.
- Blokun təsdiqinin öz limiti var: dəqiqədə 120 (`content_confirm`). Avtomatik saxlamanın limitinə (dəqiqədə 30,
  SA-C36) toxunmur. Hamısını birdən təsdiqləyən düymə yoxdur: hər hissəni müəllim özü oxuyur (D-11, SA-C13).
- Silinən müəllifin qaralaması dərhal gedir. Şəkil faylları isə növbəti `content.clean` ilə gedir (saatda bir,
  yükləmə bir gündən köhnədirsə). SA-C43 «birlikdə» deyir: fərq budur.

## 8. Yoxlanmayan və qalan risk

- Real model yoxlanmayıb, yalnız saxta server və oflayn mühərrik.
- Gəzinti Chromium-da aparılıb. Safari və Firefox yoxlanmayıb. Ekran oxuyucusu ilə əl yoxlaması olmayıb.
- Titul səhifəsinin rəsmi forması universitetlə, xarici xidmət haqqında təsdiq mətni hüquqşünasla razılaşdırılmayıb.
- Keyfiyyət demo materiallarında ölçülüb. Zəif materialda sənədin çox hissəsi boşluq qalacaq.

## 9. Rəydən sonrakı düzəlişlər (2026-12-22)

Rəydə təsdiqlənən bütün tapıntılar düzəldilib. Server tərəfin testləri `tests/integration/test_content_review.py`,
`tests/unit/test_content_domain.py`, `test_content_draft.py`, `test_content_print.py` və `test_ai_content.py`
fayllarındadır, ekranların testləri `tests/integration/test_content_page.py` (Chromium) və
`tests/unit/test_teaching_doc_view.py` fayllarında. §1-dəki rəqəmlər rəydən əvvəlki vəziyyətdir: indi 485 marşrut və 73
`lint` tapıntısı var (yeni tapıntı sənədin öz sözüdür: «Yeni bölmə», LA-06).

- `domain.to_markdown` dəyişib. Əvvəlki kodla dərc olunmuş sənədin materialı bütövlük yoxlamasında fərqli görünər. Bu
  proqram hələ heç yerdə işlədilmədiyi üçün belə sənəd yalnız sınaq bazalarında ola bilər.
