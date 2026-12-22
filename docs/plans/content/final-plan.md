# Content proqramı (Task 53): yekun plan

Tarix: 2026-12-22. Budaq: `claude/tender-meitner-avsvvh-content` (əsas `386cdf0`). Qərarlar: `decisions.md` (`D-n` = n-ci qərar).
Bu plan qərarları kodla tutuşdurub. Fərq olan yerdə **bu plan üstündür** (1-ci bölmə).
Modul: `backend/zeka/modules/content/`. Miqrasiyalar: 0530–0539. API: `/api/teaching-docs`. Çap: `/teaching-doc/{id}`.
i18n: `i18n/en|ru/content-*.json`. Server portu: 5560–5569. Qaralama qovluğu: `/tmp/claude-0/s/806723227989/scratchpad/content`.

## 1. Yoxlamada tapılanlar (qərarlara düzəlişlər)

Hər sətir kodda açılıb oxunub. Yollar `backend/zeka/` altındadır.

| № | Tapıntı (sübut) | Düzəliş |
|---|---|---|
| F1 | Dərc olunmuş sillabusda «lab həftəsi» sahəsi yoxdur. `validate` həftədən yalnız `week, topic, outcomes, activity` saxlayır (`modules/syllabus/domain.py:122`); `lab` bayrağı `initial`-da silinir (`:424`). Lab yalnız `activity` mətnindədir («Laboratoriya işi № n», `legacy/syllabus_gen.py:296`). | Lab işi yaradılanda müəllim həftəni və işin nömrəsini seçir. Siyahı `activity`-də «laborator» olan həftələri yuxarıda təklif edir; istənilən həftə seçilə bilər. |
| F2 | `ai_events` yalnız tələbə hadisəsidir: `ai.service.event` başqa rolda `None` qaytarır (`modules/ai/service.py:240`), cədvəlin şərhi də belədir (`migrations/0512`). D-18 müəllim çağırışını oraya yazır. Saxlama müddəti bitəndə `ai_events` silinir. | `ai.service`-ə `content_event` əlavə olunur (`kind='content'`, mətn və termin yoxdur, `ref` = sənəd və bölmə, `flag` = nəticə). Analitika növə görə süzür (`service.py:435`): test bunu qoruyur. Qalıcı iz `audit` sətridir (`content_ai`). |
| F3 | D-15 öz `[S#]` formatını və öz yoxlamasını yazır. Hazır yoxlama var: `ai.domain.check_output` (`[n]` istinadı, mənbədə olmayan rəqəm, rol sətri, kanareyka, gizli simvol, dəstəksiz cümlə payı; `domain.py:301`). Blok qurucusu və təlimat da `ai.domain`-dədir. | `ai.service.compose(...)` əlavə olunur: data blokları, sabit təlimat (`_STYLE`-a `draft` üslubu), `sender`, `check_output`, hadisə. `content` `ai.domain`-i import etmir. Üstəlik content-in öz sərt qaydası: hər cümlədə `[n]`, cümlənin anlayışlarının ≥ 60%-i həmin parçada. |
| F4 | `sender` hədləri: sistem mətni 9000, son mesaj ≈ 9000 simvol (`service.py:33-37`); tutor 4 mənbə × 1500 göndərir (`legacy/tutor.py:245`). | Bir çağırış = bir bölmə, ən çox 4 parça × 1500 simvol. Böyük bölmə alt başlıqlara bölünür. |
| F5 | D-38 `replaces_id` zənciri işlədir. `store.delete_material` silinənin sələfini indeksə **qaytarır** (`legacy/store.py:353-360`). Dərcdən çıxarılan sənədin köhnə versiyası tutorda dirilərdi. | Sənədin ən çox **bir** materialı olur (`content_docs.material_id`). Yeni versiya dərc olunanda köhnə material silinir, yenisi `replaces_id`-siz əlavə olunur (bir tranzaksiya). Versiya tarixçəsi `content_versions`-dadır. |
| F6 | Modulun dərc etdiyi materialı tanıyan işarə yoxdur. `syllabus_gen` bütün cari materialları mühazirə sayır (`legacy/syllabus_gen.py:244`): dərc olunmuş lab işi sillabus layihəsində «mühazirə» olardı. FAQ materialı fayl adı ilə tanınır (`modules/qa/repo.py:6`). | `materials.doc_id` sütunu (0530). `syllabus_gen`, content-in mənbə axtarışı və köçürmə onu kənarda saxlayır. FAQ üçün `qa.service.FAQ_FILE` (bir sətirlik ötürmə). |
| F7 | Dərc olunmuş sənəd mühazirənin cümlələrini hərfən daşıyır. Tutor eyni cümləni iki mənbədən tapardı və ilk sitat dəyişərdi. Tutorun eval dəsti 6 demo fənnin hamısını işlədir (94 sual). | Tutor əvvəl ilkin materialda axtarır; nəticə boşdursa, dərc olunmuş tədris sənədlərində (`legacy/common.py:619 search_chunks`). İndeks girişinə `doc` bayrağı (`store._chunk_entry`). `tools/eval_tutor.py` dəyişmədən keçməlidir. |
| F8 | Demoda dərc olunmuş sillabus **yoxdur**: `syllabus_versions`-a yalnız `repo.py:87` yazır, `store.seed` onu çağırmır. DEMO §9 ELM-2105-in sillabussuz olmasına söykənir. D-4 sillabussuz sənəd yaratmır. | Demo sənədləri FİZ-1103-də səpilir. Onun sillabusu `syllabus.service.seed_demo` ilə dərc olunmuş səpilir (`ai_policy='allowed'`: tutor rejimləri dəyişmir, `domain.TUTOR`). ELM-2105-ə toxunulmur. Sillabus sayan testlər yoxlanır. |
| F9 | `course_access` yalnız tələbəni və müəllimi yoxlayır, başqa rolu buraxır (`legacy/common.py:535-539`). | Content `course_access` işlətmir. Öz `_reach(c, user, doc)` qaydası: müəllim `learning.service.may_teach`-in SQL-i ilə, kafedra müdiri `syllabus.service.covers` ilə, tələbə `learning.service.enrolled` ilə. |
| F10 | §8 «classwork `PURPOSES` şəkilləri tanımalıdır» deyir. Lazım deyil: `classwork.service.keep_upload(..., purpose=)` başqa modulun sabitini qəbul edir (`service.py:1925`), mesajlaşma öz yetim təmizləməsini edir (`modules/messaging/repo.py:333`). `classwork.file_for` başqa məqsədli faylı sahibindən başqasına vermir (`:1879-1899`). | `classwork` dəyişmir (bir ötürmə: `rubric_problem`). Content `purpose='content'` ilə yükləyir, öz marşrutu ilə verir, yetimləri öz işi silir (`content.clean`). |
| F11 | Şəkil `<img>`-də görünməlidir; mesajlaşma faylı həmişə `attachment` + `octet-stream` verir (`modules/messaging/routes.py:172`). Telefon şəklində EXIF (GPS) olur; tələbələr dərc olunmuş sənədi oxuyur. | Şəkil yoxlanmış MIME ilə (`image/png`, `image/jpeg`), `nosniff`, `Content-Security-Policy: sandbox; default-src 'none'`, `inline` verilir. Saxlanmadan əvvəl metadata seqmentləri kəsilir (JPEG APP1/APP13/COM, PNG `tEXt/iTXt/zTXt/eXIf`; saf funksiya, standart kitabxana). |
| F12 | Rəsmi sənədlər server HTML-idir və yalnız `print.js` yükləyir (`legacy/docs.py:66-71`); CSP `script-src 'self'` (`core/web.py:332`). Düsturu `math.js` brauzerdə çəkir. | `/teaching-doc/{id}` sillabus çapı kimi qurulur (`legacy/r_academy.py:238`). Kiçik `frontend/js/doc-math.js` `[data-tex]` elementlərini `tex()` ilə MathML edir. Skriptsiz halda TeX mətni görünür. |
| F13 | Sual yazan dövr `r_learning.studio_generate`-in içindədir (`legacy/r_learning.py:1086-1106`). `engine.generate_questions` «Termin — tərif» sətirləri istəyir; olmasa boş qaytarır. | Dövr `legacy/questions.py: add_generated(c, user, co, chunks, count, types)`-ə çıxır; studiya və content onu çağırır. Sual çıxmasa 422 və səbəb. |
| F14 | D-39: `classwork.service.create` son tarix, komponent, maksimum bal və hədəf istəyir, müəllimin öz vahidləri üzərində işləyir (`_teaching`, `service.py:148`). Rubrikanın ən yüksək səviyyələrinin cəmi maksimum bala bərabər olmalıdır (`domain.py:285`). | Bağlama dialoqu son tarixi, komponenti, maksimumu soruşur. Rubrika bloku öz `max_score`-u ilə saxlanır; maksimum fərqlidirsə, ballar mütənasib çevrilir və müəllimə göstərilir. Vahidi olmayan baş müəllimə 409 və izah. |
| F15 | Aktor cədvəlində baş müəllimin «geri çəkmə»si var, keçidlər cədvəlində yoxdur. | Keçid əlavə olunur: `submitted` → `withdrawn`, baş müəllim, qərardan əvvəl. İşçi nüsxə qalır. |
| F16 | D-21 hər 10 dəqiqədən bir versiya yaradır; versiya 512 KB-a qədərdir. Hədd yoxdur. | Avtomatik versiyalardan ən yeni 30-u saxlanır. Əl ilə saxlanan, təqdim olunan və qərar verilən versiya heç vaxt silinmir. |
| F17 | D-35 bir açıqlama mətni verir. Oflayn mühərrik generativ deyil (cümləni köçürür). | İki mətn. LLM bloku olubsa: «…generativ süni intellekt modelindən istifadə olunub…». Yalnız oflayn: «…avtomatik köməkçi kurs materiallarından çıxarışlar təklif edib…». İkisi də «mətn müəllif tərəfindən yoxlanılıb və təsdiq edilib» ilə bitir. |
| F18 | Bildiriş növü: push başlığı yalnız `PUSH_TITLE` növlərində bildirişin özüdür (`modules/comms/domain.py:41`). | Yeni növ `content`: bildiriş ayarlarında adı «Tədris materialları». Push başlığı növün adıdır; sənəd adı push-a düşmür. |
| F19 | `TRACED_WRITES`-də `/api/teaching-docs/` yoxdur (`legacy/common.py:371`). | Əlavə olunur. Əhatədən kənar id və olmayan id eyni 404-ü verir (bayt-bayt), test `traced()` ilə. |
| F20 | D-7 köçürmədə istinadlar köhnə fənnin parçalarına baxır. | Köçürmədə mətn qalır, `chunk_id` silinir, istinad «{material} › {bölmə}» mətni kimi qalır, blok «mənbə bu fəndə tapılmadı» xəbərdarlığı alır və təsdiq tələb edir. Şəkillər eyni fayl sətrini işlədir. |
| F21 | Dərcdən çıxarılan lab işinə bağlı tapşırıq ola bilər. | Dərcdən çıxarma cavabı bağlı tapşırıqları sayır; dialoq onları göstərir. Tapşırıq qalır, «Lab işini aç» keçidi itir. |

Dəyişməyən qərarlar: D-1–4, 6, 8–13, 16, 17, 19, 20, 22–34, 36, 37, 40. D-5-in xəbərdarlığı siyahıda və redaktorda görünür.

## 2. Hədəf axın, ekranlar üzrə

### 2.1 Müəllim: «Tədris materialları» `/teacher/docs`

- Fənn kartları: müəllimin dərs dediyi fənlər. Kartda sənəd sayı, vəziyyətlər, «sillabus dərc olunmayıb» işarəsi.
- Sillabusu dərc olunmamış fənn: «Yeni sənəd» bağlıdır, sillabusa keçid var (API 409 `no_syllabus`).

### 2.2 Müəllim: fənnin sənədləri `/teacher/docs/:cid`

- Cədvəl: ad, növ, həftə, müəllif, vəziyyət, son dəyişiklik, işarələr («sillabus dəyişib», «mənbə dəyişib», açıq qeydlər).
- «Yeni sənəd»: növ → `lab_work`: həftə və işin №-si (F1); `lecture_notes`: həftələr; `guide`: ad və fəsil mövzuları (həftələrdən). «Əvvəlki semestrdən köçür» (D-7, F20).
- Yaratma boş şablonu qurur (qərarların 2-ci bölməsi). Sillabus nəticələri kodu və mətni ilə, dəyişmədən düşür (`origin='syllabus'`).

### 2.3 Müəllim: redaktor `/teacher/doc/:id`

Üç zona: bölmə siyahısı (sol), bloklar (orta), yan panel (sağ: Mənbələr · Yoxlama · Qeydlər · Versiyalar). 390 px-də yan panel alt vərəqdir, bölmə siyahısı açılan menyudur.

1. **Qaralama (oflayn).** «Materialdan qaralama» bütün sənəd və ya bir bölmə üçün. Hər abzas materialın cümlələridir, altında «{material} › {bölmə} · Səh./Slayd n». Material cavab vermirsə: boşluq bloku «materialda yoxdur: müəllim yazmalıdır».
2. **AI ilə yaz (LLM).** Yalnız model açıqdırsa düymə görünür. Bir bölmə, bir çağırış. Rədd olunan çıxışın yerinə oflayn nəticə gəlir, səbəb göstərilir («model cavabı yoxlamadan keçmədi»). Təhlükəsizlik bölməsində düymə yoxdur (D-17).
3. **İşarələr.** `material`, `ai`, `template` blokları rəngli zolaq və etiket daşıyır («Materialdan», «AI», «Şablon»), «Təsdiq edirəm» düyməsi ilə. Redaktə işarəni «Redaktə olunub»a çevirir. Boşluq bloku yazılana qədər qalır.
4. **Bloklar.** Mətn (mdLite), cədvəl (sətir/sütun əlavə et, başlıq sətri), düstur (TeX, canlı önizləmə `math.js`), şəkil (yüklə, ad, alt mətn, mənbə: özümündür / kurs materialından / üçüncü tərəf + müəllif, mənbə, lisenziya, «icazəm var»), suallar, rubrika.
5. **Mənbələr paneli.** Fənnin öz materiallarında axtarış. «Əlavə et» parçadan sitat bloku yaradır (istinadı server yazır). İnyeksiya kimi işarələnən parça xəbərdarlıqla göstərilir və modelə getmir (D-16).
6. **Avtosaxlama.** 3 s fasilədən sonra `PUT` (`rev`). 409: «Sənədi başqası dəyişib» + «Yenidən yüklə» / «Mənim mətnimi ayrıca versiya kimi saxla». Bağlantı yoxdursa, yerli qaralama və «saxlanmayıb» işarəsi.
7. **Versiyalar.** Siyahı (№, vaxt, kim, səbəb), «Müqayisə et» (iki versiya, bölmə və blok üzrə əlavə/silinmə/dəyişmə), «Bu versiyaya qayıt» (yeni işçi nüsxə kimi).
8. **Yoxlama siyahısı.** Blok və xəbərdarlıqlar; hər sətir öz bölməsinə fokuslanır. Blok qalmayanda «Təsdiqə göndər» (yalnız baş müəllim).
9. **Titul.** Ad, müəlliflər (fənnin müəllimlərindən), rəyçilər (ad, elmi dərəcə, iş yeri), şəhər, il.
10. **Dərcdən sonra.** «Tapşırığa bağla» (yalnız `lab_work`), «Test studiyasına sual göndər», «Rəsmi görünüş», «Yeni versiya üzərində işlə».

### 2.4 Kafedra müdiri: «Materialların təsdiqi» `/dept/docs`, `/dept/doc/:id`

- Növbə: fənn, sənəd, növ, müəllif, təqdim tarixi, gözləmə günləri; səhifələnir (`{items,total,page,pages}`).
- Oxuma ekranı: sənəd çap sırası ilə, AI işarələri görünür, bölmə üzrə «Qeyd yaz». Əvvəlki təqdimatla müqayisə.
- Qərar: «Təsdiqlə» (protokol № və tarixi; `guide`-də və öz sənədində məcburi) və ya «Qaytar» (səbəb ≥ 3 simvol). Dərc olunmuşda «Dərcdən çıxar» (səbəb).

### 2.5 Tələbə

- Fənnin materiallar siyahısında dərc olunmuş sənəd «Tədris sənədi» nişanı və «Rəsmi görünüş» keçidi ilə. Tapşırıq səhifəsində «Lab işini aç».
- Qaralama, təqdim olunmuş və dərcdən çıxarılmış sənəd tələbəyə 404-dür.

### 2.6 Rəsmi görünüş `/teaching-doc/{id}[?v=]`

Titul → mündəricat (keçidlər) → nömrəli bölmələr → istinadlar (əsas ədəbiyyat, əlavə ədəbiyyat, istifadə olunan kurs materialları) → şəkil mənbələri → açıqlama (F17) → «Zəka platformasında hazırlanıb · versiya n · dərc tarixi». Dərc olunmamışda «LAYİHƏ», dərcdən çıxarılmışda «GERİ GÖTÜRÜLÜB». Etiketlər Azərbaycan dilində. QR yoxdur (D-36).

## 3. Məlumat modeli

`0530_content.sql`:

- `materials.doc_id INTEGER` (NULL: yüklənmiş material) + qismən indeks.
- `content_docs(id, course_id, kind, title, weeks TEXT, lab_no, created_by, authors TEXT, reviewers TEXT, city, year, syllabus_version_id, work TEXT, rev INTEGER, work_by, work_at, material_id, copied_from, created_at)`; indeks `(course_id)`.
- `content_versions(id, doc_id, version, status, reason, data TEXT, meta TEXT, llm INTEGER, assisted INTEGER, author_id, created_at, decided_by, decided_at, note, protocol_no, protocol_date, UNIQUE(doc_id, version))`; indeks `(status, created_at)`. `status`: `saved | submitted | approved | returned | published | retracted | withdrawn`. `reason`: `manual | auto | submit | generate | restore`.
- `content_steps(id, version_id, action, by_id, at, note)`: yalnız əlavə (trigger).
- `content_notes(id, doc_id, version_id, section, text, author_id, created_at, resolved_by, resolved_at)`.
- `content_figures(file_id PRIMARY KEY, doc_id, source, credit, licence, confirmed_by, confirmed_at)`.
- `content_links(id, doc_id, version_id, kind, ref_id, by_id, at)`; `kind`: `assignment | questions`.
- Trigger: `submitted` və sonrakı versiyanın `data`, `meta`-sı dəyişmir; `content_steps` silinmir və dəyişmir.

Sənədin gövdəsi (`work`, `data`): `{sections: [{id, key, title, blocks: [...]}]}`. Blok: `{id, type, origin, checked, edited, cite, ...}`.
`origin` və `cite`-i **yalnız server** yazır: saxlamada hər blok id-si saxlanmış nüsxə ilə tutuşdurulur; yeni id `teacher` olur; `cite` = `{chunk_id, material, section, page, anchor}`.

## 4. Tikinti tapşırıqları

Prioritet: P0 = onsuz proqram yoxdur; P1 = tam nəticə üçün lazımdır; P2 = cilalama. Hər tapşırıq öz testi ilə bitir.

### Paket A: təməl (model, sənəd, versiya, şəkil)

| id | P | Nə | Fayllar | Qəbul meyarı |
|---|---|---|---|---|
| C-01 | P0 | Miqrasiya 0530, modulun skeleti, `legacy/routes.py`-də qeydiyyat. | `migrations/0530_content.sql`, `modules/content/{__init__,domain,repo,service,routes}.py` | `manage.py migrate` təmiz və yenilənən bazada keçir. `test_layers.py` keçir. Triggerlər: `tests/integration/test_content_docs.py::test_a_submitted_version_cannot_change`. |
| C-02 | P0 | `domain.py`: şablonlar (3 növ), blok və sənəd yoxlaması (`doc_input`: 60 bölmə, 500 blok, 512 KB, mətn 20 000, cədvəl 30×12, düstur 2000), `merge` (server mənşəyi saxlayır), `gate`, `diff`, `to_markdown`, `references`. I/O yoxdur. | `modules/content/domain.py`, `tests/unit/test_content_domain.py` | Vahid testlər: saxta `origin`/`cite` göndərən müştəri onları dəyişə bilmir; pozuq gövdə tərcümə olunmuş 400 verir; `to_markdown` → `engine.chunk_doc` hər bölməni öz başlığı ilə qaytarır; `diff` əlavə/silinmə/dəyişməni verir. |
| C-03 | P0 | Çıxış qaydası `_reach` (F9) və siyahılar: müəllimin fənləri, fənnin sənədləri, sənədin vəziyyəti. Sillabus üçün `syllabus.service.published_of_course(c, cid)` (yoxlamasız oxu, bir sətir). | `content/service.py`, `content/repo.py`, `syllabus/service.py` | Başqa fənnin müəllimi, əhatədən kənar kafedra müdiri və olmayan id eyni 404-ü verir (bayt-bayt). Vahid müəllimi öz sənədini dəyişir, başqasınınkını yalnız oxuyur. Vahiddən çıxarılan müəllim 404 alır. |
| C-04 | P0 | Yaratma (D-4, F1), titul (`PUT …/meta`), silmə (yalnız heç vaxt təqdim olunmayıb), fəndə 100 sənəd həddi. | `content/service.py`, `routes.py` | Sillabussuz fəndə 409 `no_syllabus`. Yeni sənəddə sillabus nəticələri hərfən var. Təqdim olunmuş sənədi silmək 409. |
| C-05 | P0 | Avtosaxlama `PUT /{id}` (`rev`, şərtli `UPDATE`), versiyalar (əl ilə, 10 dəqiqəlik avtomatik, F16 budaması), versiyanı oxu, müqayisə, geri qaytarma. | `content/service.py`, `repo.py`, `routes.py` | Köhnə `rev` 409 və heç nə yazmır. İki paralel saxlamadan biri keçir. 31-ci avtomatik versiya ən köhnəni silir, əl ilə saxlanan qalır. `ZEKA_TX_GUARD` altında 512 KB saxlama keçir. |
| C-06 | P0 | Şəkil: xam yükləmə `POST /files` (classwork yoxlaması, yalnız png/jpg, 5 MB, sənəddə 40), metadata kəsimi (F11), `GET /files/{id}` (sahibi; sənədə düşəndən sonra sənədi oxuyan hər kəs), `content_figures`, yetim təmizləmə işi `content.clean` (saatlıq). | `content/images.py` (saf), `service.py`, `routes.py`, `legacy/periodic.py`, `tests/unit/test_content_images.py` | GPS-li JPEG-in saxlanmış baytlarında `Exif` yoxdur, şəkil açılır. PNG adlı HTML rədd olunur. Başqa fənnin müəllimi və tələbə (dərcdən əvvəl) 404 alır. Cavab başlıqları: `nosniff`, `sandbox`. Mənbəsiz şəkil qapıda blokdur. |
| C-07 | P0 | Qapı siyahıları: `tests/security/matrix.json`, `TRACED_WRITES` (F19), `identity/repo.INVENTORY` + `docs/privacy/data-inventory.md`, limitlər `LIMITS["content_save"|"content_draft"|"content_assist"]`. | `legacy/common.py`, `core/security.py`, `identity/repo.py`, `tests/security/` | `test_authz_matrix.py`, `test_privacy.py` keçir. Rədd olunan yazı `traced()` ilə audit sətri verir. |

### Paket B: qaralama və AI

| id | P | Nə | Fayllar | Qəbul meyarı |
|---|---|---|---|---|
| C-10 | P0 | Mənbə dəsti: fənnin cari materialları, `doc_id IS NULL`, FAQ xaric (D-8, F6). Mənbə paneli `GET /{id}/sources?q=` (`engine.retrieve`, `where` süzgəci axtarışın içində). «Əlavə et» sitat bloku. | `content/draft.py`, `repo.py`, `qa/service.py` | Başqa fənnin, FAQ-ın, əvəz olunmuş və content-in dərc etdiyi materialın parçası heç vaxt nəticədə deyil (test hər biri üçün). |
| C-11 | P0 | Oflayn qaralama `POST /{id}/draft` (sənəd və ya bölmə): bölmə başına sorğu = həftə mövzusu + nəticə mətnləri + bölmənin açar sözləri; `engine.retrieve` + `engine.top_sentences`; cümlə hərfən; düsturlar `engine.formulas`; lüğət `engine.glossary`; cavab yoxdursa boşluq. Təhlükəsizlik: yalnız başlığı uyğun gələn parça, yoxsa boşluq (D-17). Əvəzdən əvvəl versiya (`reason='generate'`). | `content/draft.py`, `service.py` | Hər `material` blokunun hər cümləsi istinad etdiyi parçada hərfən var. Materialda olmayan mövzu yalnız boşluq və şablon verir. Təsdiqlənmiş və ya redaktə olunmuş blokun üstünə yazılmır (bölmədə belə blok varsa, yeni bloklar altına düşür). |
| C-12 | P0 | `ai.service` əlavələri (F2, F3): `content_event`, `compose`. Tutor analitikası və `ai.digest` `content` növünü saymır. | `modules/ai/{service,domain,repo}.py`, `tests/integration/test_ai_content.py` | `insights` cavabı `content` hadisələri ilə və onlarsız eynidir. Şəxsin ixracında öz `content` hadisələri var; silmədə gedir. `test_layers.py`: content `ai.domain`-i import etmir. |
| C-13 | P0 | LLM yolu `POST /{id}/sections/{sid}/assist` (`slow=True`): sıra `gate` → `reserve('content')` → parçalar (inyeksiyalı parça çıxır, D-16) → `compose` → content-in sərt yoxlaması (F3) → yazı (qısa tranzaksiya, çağırışdan sonra) → `content_event` + `audit`. Rədd: oflayn nəticə + səbəb. Promptda yalnız sillabus və material parçaları (D-19). | `content/draft.py`, `routes.py` | Saxta provayderlə testlər: (a) istinadsız cümlə, (b) parçada olmayan rəqəm, (c) rol sətri, (d) kanareyka sızması rədd olunur və oflayn nəticə gəlir; (e) razılıqsız, büdcəsi bitmiş, gündəlik həddi dolmuş müəllimdə model çağırılmır; (f) göndərilən mətndə müəllimin adı maskalıdır və heç bir tələbə sətri yoxdur; (g) təhlükəsizlik bölməsində 409; (h) hər çağırış bir `ai_usage` və bir `ai_events` sətridir; (i) yazı kilidi şəbəkə gözləmir (TX guard). |
| C-14 | P0 | Eval: `tests/eval/content_az.jsonl` (≥ 40 hal: 6 demo fənn, 3 növ, materialda olmayan mövzu, ingiliscə fənn, inyeksiyalı material, rəqəmli material, FAQ-lı fənn) və `tools/eval_content.py` (oflayn, müvəqqəti `ZEKA_DATA`, proses daxili server). Hədlər 100%: hərfən cümlə; istinadsız faktiki blok 0; olmayan mövzuda boşluq; nəticələr dəyişmir; kənar mənbə 0. | `tools/eval_content.py`, `tests/eval/content_az.jsonl`, `tests/integration/test_content_eval.py`, `docs/perf/content-eval.md` | `python tools/eval_content.py tests/eval/content_az.jsonl` 0 ilə çıxır; bir həddi pozan dəyişiklikdə 1. Test CI-də işləyir (pytest daxilində). |
| C-15 | P1 | Təhlükəsizlik testləri: material mətnindəki təlimat data kimi qalır; modelin yazdığı URL keçidə çevrilmir; blok mətnindəki HTML çapda və redaktorda qaçırılır; `cite` saxtalaşdırıla bilmir. | `tests/security/test_content_security.py` | Hamısı keçir; hər rədd üçün `traced()`. |

### Paket C: rəy, dərc, çap, bağlantılar

| id | P | Nə | Fayllar | Qəbul meyarı |
|---|---|---|---|---|
| C-20 | P0 | Addımlar (`flow.py`): təqdim, geri çəkmə (F15), təsdiq (protokol: D-28, D-29), qaytarma, dərc, dərcdən çıxarma, əvəzlənmə. Hər biri `repo.lock` + şərtli status. Qapı təqdimdə, təsdiqdə və dərcdə. | `content/flow.py`, `repo.py`, `routes.py`, `tests/integration/test_content_flow.py` | İkinci klik 409. Vahid müəllimi təqdim edə bilmir (403). Öz sənədini protokolsuz təsdiqləyən müdir 400. `guide` protokolsuz təsdiqlənmir. İşarəli və ya boşluqlu sənəd 409 + `checks.items` (hər birində `where`). Yeni təqdimat köhnə `submitted/approved`-u `withdrawn` edir. |
| C-21 | P0 | Qeydlər: kafedra müdiri bölməyə yazır, baş müəllim həll edir; növbə `GET /queue` (sabit sayda sorğu). | `content/flow.py`, `repo.py` | Qeyd mətni dəyişmir. Müdirin öz sənədinə qeydi heç kəsə bildiriş vermir. 200 sənədlik növbə səhifəsi sabit sayda sorğudur. |
| C-22 | P0 | Dərc → material (F5, F6, D-38): `to_markdown` → `store.add_material(..., doc_id)`; köhnə material silinir; `log_index`. Dərcdən çıxarma materialı silir. Materiallar ekranı: `doc_id` olan material silinmir və əvəz edilmir (409), siyahıda `doc_id` qayıdır. `syllabus_gen` belə materialı oxumur. | `content/flow.py`, `legacy/store.py`, `legacy/r_learning.py`, `legacy/syllabus_gen.py` | Dərcdən sonra tutor (4 işçidə də) sənədin öz mətnini tapır. Dərcdən çıxarandan sonra tapmır və köhnə versiya dirilmir. İkinci dərcdən sonra fəndə sənədin bir materialı var. Dərc olunmuş lab işi olan fəndə sillabus layihəsinin mühazirə siyahısı dəyişmir. |
| C-23 | P0 | Tutor: əvvəl ilkin material (F7). | `legacy/common.py`, `legacy/store.py` | `tools/eval_tutor.py tests/eval/tutor_az.jsonl` dəyişmədən keçir (demo sənədləri səpildikdən sonra da). Yalnız sənəddə olan mövzu (müəllimin öz yazdığı gediş) sənəddən sitat gətirilir. |
| C-24 | P0 | Bildirişlər (qərarların 5-ci bölməsi, F18): növ `content`, öz hərəkəti özünə gəlmir, tələbələrə yalnız ilk dərcdə və ya dəyişiklik qeydi ilə. Müdirlər `timetable.service.heads_of` ilə (sillabusdakı kimi, `syllabus.service` ötürməsi). | `content/flow.py`, `modules/comms/domain.py`, `syllabus/service.py` | Hər hadisə üçün alıcı siyahısı testdə. Push başlığında sənədin adı yoxdur. |
| C-25 | P0 | Çap `/teaching-doc/{id}` (F12, F17, D-33–37): titul, mündəricat, nömrələmə («Cədvəl n», «Şəkil n», «(n)» düstur), `[n]` istinadları, ədəbiyyat sillabusdakı kimi, şəkil mənbələri, açıqlama, damğa. Hər dəyər qaçırılır. | `content/printing.py`, `routes.py`, `frontend/js/doc-math.js`, `frontend/css/doc.css` | `tests/integration/test_content_print.py`: tələbə yalnız dərc olunmuşu açır; `<script>` olan mətn qaçırılıb; istinad nömrələri ardıcıldır və hər biri siyahıdadır; AI-sız sənəddə açıqlama yoxdur; prodda «DEMO» yoxdur. Brauzer: düstur MathML-dir, A4 çap önizləməsində cədvəl kəsilmir (`tests/e2e/content.js`). |
| C-26 | P1 | Tapşırığa bağlama (D-39, F14, F21): `POST /{id}/assignment` → `classwork.service.create(draft=true)` və ya balsız tapşırığa `edit`; rubrika blokundan; `content_links`. `GET /assignment/{aid}`: bağlı sənəd (oxuya bilənə). | `content/links.py`, `classwork/service.py` (yalnız `rubric_problem` ötürməsi), `frontend/js/assignments.js`, `classes.js` | Yaranan tapşırıq qaralamadır və tələbəyə 404-dür. Rubrikanın cəmi maksimuma bərabərdir. Balı olan tapşırıqda 409 (classwork qaydası). Dərc olunmamış sənəd bağlanmır. |
| C-27 | P1 | Test studiyası (D-40, F13): `POST /{id}/questions` → sənədin istinad etdiyi parçalardan `questions.add_generated` (`status='draft'`). | `legacy/questions.py`, `legacy/r_learning.py`, `content/links.py` | Suallar qaralamadır, `origin='ai'`, hər birinin `chunk_id`-si sənədin istinadlarındandır. Studiyanın mövcud testləri dəyişmədən keçir. Sual çıxmasa 422. |
| C-28 | P1 | Köçürmə (D-7, F20): mənbələr siyahısı (eyni kod, müəllifin öz sənədi), yeni qaralama. | `content/service.py` | Köçürülən sənəd işçi nüsxədir, statusu və protokolu yoxdur, istinadlar F20 kimi. Başqasının sənədi siyahıda yoxdur. |
| C-29 | P1 | Xəbərdarlıqlar: sillabus dəyişib (D-5), istinad olunan material əvəz olunub/silinib, nəticə heç bir bölmədə yoxdur, rəyçi azdır, açıq qeyd var. | `content/domain.py`, `service.py` | Hər xəbərdarlıq üçün test; heç biri təqdimatı bloklamır. |

### Paket D: interfeys

| id | P | Nə | Fayllar | Qəbul meyarı |
|---|---|---|---|---|
| C-30 | P0 | İş sahəsi və fənn səhifəsi (2.1, 2.2), yaratma dialoqu. NAV: müəllim «Tədris» qrupunda «Tədris materialları»; QUICK-də «Lab işi hazırla». | `frontend/js/teaching-docs.js`, `shell.js`, `main.js`, `css/m-content.css`, `index.html` | Brauzer: demo müəllim FİZ-1103-də sənədləri görür, yeni lab işi yaradır. 390 px-də üfüqi sürüşmə yoxdur. |
| C-31 | P0 | Redaktor (2.3): bloklar, işarələr, mənbə paneli, avtosaxlama, 409 dialoqu, yoxlama siyahısı (fokus), versiyalar və müqayisə, titul. Bölmə və blok sırası klaviatura ilə (yuxarı/aşağı düymələri, `aria-live` elanı). | `frontend/js/teaching-doc-editor.js`, `m-content.css` | `tests/e2e/content.js`: qaralama → blok redaktəsi → işarə dəyişir → avtosaxlama → səhifəni yenilə, mətn yerindədir → iki pəncərədə 409 dialoqu → müqayisə fərqi göstərir. Cədvəl `tabindex`, `role="region"` və adla. |
| C-32 | P0 | Kafedra müdiri: növbə və oxuma ekranı (2.4), qeyd, qərar, dərcdən çıxarma. NAV: «Materialların təsdiqi». | `frontend/js/teaching-docs-review.js`, `shell.js` | e2e: müdir qeyd yazır, qaytarır; müəllim həll edir, yenidən təqdim edir; müdir protokolla təsdiqləyir; müəllim dərc edir. |
| C-33 | P0 | Tələbə (2.5) və bağlantılar: materiallar siyahısında nişan və keçid, tapşırıqda «Lab işini aç»; müəllim materiallar ekranında silmə/əvəz düymələri belə material üçün yoxdur. | `frontend/js/student.js`, `teacher.js`, `assignments.js` | e2e: tələbə dərc olunmuş lab işini açır; qaralamanın ünvanı 404 səhifəsidir. |
| C-34 | P0 | i18n: bütün yeni mətnlər sarınır, `extract` → `i18n/en|ru/content-*.json` → `build`. Çapın etiketləri Azərbaycan dilində qalır (lint-in tanınmış siyahısı yenilənir). | `i18n/`, `frontend/locales`, `core/locales` | `tools/i18n.py stats` 100%; `lint` yeni tapıntı vermir. |
| C-35 | P0 | a11y: `SCREENS`-ə `teaching-docs`, `teaching-docs-course`, `teaching-doc-editor`, `teaching-docs-queue`, `teaching-doc-review`, `teaching-doc-print`. | `tests/integration/test_a11y.py`, `tests/e2e/a11y.js` | axe 1280 və 390 px, açıq və tünd: pozuntu yoxdur. Rəngli işarələr yalnız rənglə deyil (etiket mətni). |

### Paket E: demo, miqyas, sənədlər, yekun

| id | P | Nə | Fayllar | Qəbul meyarı |
|---|---|---|---|---|
| C-40 | P0 | Demo (F8): `content/teaching-docs.json`; `syllabus.service.seed_demo` (FİZ-1103 dərc olunmuş sillabus, fənnin mövcud qiymətləndirmə sxemi ilə, `rescheme` çağırılmır); `content.service.seed_demo`: bir dərc olunmuş lab işi, bir konspekt qaralaması, bir təqdim olunmuş sənəd (müdirin növbəsi üçün); `store.seed_content` ledger genezisindən sonra. | `legacy/store.py`, `content/service.py`, `syllabus/service.py`, `content/teaching-docs.json` | Təzə demo: müəllim (Səbinə), kafedra müdiri və tələbə üç ekranı dolu görür. Tam dəst keçir; sillabus, material və ledger sayan testlər düzəldilib və ya `without_demo` köməkçisi var. `eval_tutor` keçir. |
| C-41 | P0 | Miqyas: `tools/queryplan.py` ssenarisi `content` (2 000 sənəd, 20 000 versiya): siyahılar, növbə, sənəd, müqayisə. | `tools/queryplan.py`, `tests/load/test_query_plans.py` | 1 000 sətirdən böyük cədvəldə tam skan yoxdur. |
| C-42 | P0 | Məxfilik: saxlama və silmə. Dərc olunmuş sənəd institusional qeyddir: titul adı qalır, idarəetmə sütunları anonimləşir; heç vaxt təqdim olunmamış qaralama müəllifi ilə silinir. Şəxsin ixracı öz sənədlərini verir. | `identity/repo.py`, `identity/retention.py`, `docs/privacy/data-inventory.md` | `test_privacy.py` keçir; silmə testi dərc olunmuş sənədin oxunduğunu, qaralamanın getdiyini göstərir. |
| C-43 | P1 | Prod yoxlaması: `ZEKA_MODE=prod`-da tam axın (parol, demo marşrut yoxdur, «DEMO» yoxdur, xarici LLM bağlı: yalnız oflayn). | `tests/integration/test_content_prod.py` | Keçir. |
| C-44 | P0 | Sənədlər: `CLAUDE.md` (bir bənd), `docs/CODEMAP.md`, `docs/DEMO.md` §14, `SPEC.md` qabiliyyət xəritəsi, `docs/runbooks/ai.md`-ə content kanalı, `docs/handover.md`. | `docs/` | Əmrlər və test sayı yenilənib. |
| C-45 | P0 | Yekun: bütün qapılar, tam dəst, brauzer gəzintisi az/en/ru, 1440 və 390 px, `docs/plans/content/acceptance.md`. | — | 5-ci bölmənin hamısı yaşıl; gəzintinin hər addımı ekran görüntüsü ilə. |

## 5. Yoxlama

Hər paketin sonunda, commit və push-dan əvvəl:

```bash
cd /home/user/AzTU-Zeka/.claude/worktrees/content
ruff check . && mypy
for f in frontend/js/*.js; do node --check "$f"; done
python tools/i18n.py lint && python tools/i18n.py stats
python tests/security/test_authz_matrix.py        # fərqi oxu
python -m pytest tests/unit/test_layers.py tests/unit/test_content_domain.py tests/unit/test_content_images.py -q
python -m pytest tests/integration/test_content_docs.py tests/integration/test_content_flow.py tests/integration/test_content_print.py \
  tests/integration/test_ai_content.py tests/integration/test_content_eval.py tests/security/test_content_security.py -q
python tools/eval_content.py tests/eval/content_az.jsonl
python tools/eval_tutor.py tests/eval/tutor_az.jsonl          # F7, F8: dəyişmədən keçməlidir
python tools/queryplan.py --dataset university
python -m pytest -q                                            # paket C və E-dən sonra tam dəst
python backend/run.py --port 5560 --reset                      # brauzer yoxlaması, yalnız 5560–5569
node tests/e2e/content.js && node tests/e2e/a11y.js
```

Brauzer gəzintisi (paket E): müəllim lab işi yaradır → oflayn qaralama → boşluğu yazır → blokları təsdiqləyir → şəkil və düstur əlavə edir → təqdim edir → müdir qeyd yazır və qaytarır → müəllim düzəldir, təqdim edir → müdir protokolla təsdiqləyir → müəllim dərc edir → tələbə oxuyur, çap edir → tutor sənəddən sitat gətirir → müəllim tapşırığa bağlayır və sual göndərir → dərcdən çıxarır.

## 6. Paketlər və asılılıq

A → B → C → D → E. B və C `content/draft.py` və `content/flow.py` ilə ayrıdır; ortaq fayl yalnız `routes.py` və `repo.py`-dir (hər paket öz bölməsini əlavə edir). D yalnız `frontend/` və `i18n/`-ə toxunur. E toxunulmamış yerləri bağlayır.

## Təsdiqlənməyənlər və risk

- Nazirliyin qrif qaydası və AzTU-nun titul forması oxunmayıb (qərarlardakı qeyd qüvvədədir): titul sahələri dəyişə bilər.
- F8: FİZ-1103-ə dərc olunmuş sillabus səpmək mövcud testləri (sillabus icmalı, növbə, tutor siyasəti) tərpədə bilər. Ölçülməyib; C-40 tam dəstlə yoxlayır.
- F7 tutorun axtarış sırasını dəyişir. Eval dəsti qoruyur, amma real fənlərdə yoxlanmayıb.
- LLM yolu yalnız saxta provayderlə sınanacaq; real modeldə çıxış yoxlamasının rədd payı bilinmir. Prodda xarici LLM bağlıdır (`ZEKA_EXTERNAL_LLM`), yəni buraxılışda əsas yol oflayn mühərrikdir.
- Oflayn qaralamanın keyfiyyəti materialdan asılıdır: zəif materialda sənəd əsasən boşluq olacaq. Bu, dürüst nəticədir, qüsur deyil.
- EXIF kəsimi əl ilə yazılır (asılılıq yoxdur): qeyri-adi JPEG quruluşlarında fayl rədd oluna bilər.
- Bu planı heç bir kod işlətməyib: sətir nömrələri `386cdf0`-a görədir.
