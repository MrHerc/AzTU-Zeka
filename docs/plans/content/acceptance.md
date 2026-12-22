# Müəllimin məzmun köməkçisi (Task 53): yekun qəbul

Tarix: 2026-12-22. Budaq: `claude/tender-meitner-avsvvh-content`. Yoxlanan kod: `ecb49db` və bu sənədin commit-indəki
düzəlişlər (§6). Plan: `final-plan.md`. Təhlükəsizlik düzəlişləri: `security-amendments.md`.

**Hökm: yerli yoxlamalar keçir, açıq funksional qüsur yoxdur.** Tam test dəsti yerli maşında işlədilməyib: onu bu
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
- İstinad sətrində materialın adı iki dəfə görünə bilər. Yalnız görünüş məsələsidir.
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
