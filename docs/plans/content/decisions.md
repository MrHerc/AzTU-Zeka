# Task 53: müəllimin tədris materialları köməkçisi — qərarlar və axın

Tarix: 2026-12-22. Modul: `modules/content`, miqrasiya `0530`, API `/api/teaching-docs`, çap `/teaching-doc/{id}`.
Hüquqi qeyd: Nazirliyin qrif qaydaları (23.12.2013, № 927, edu.gov.az) və «Müəlliflik hüququ və əlaqəli hüquqlar haqqında» Qanun (№ 115-IQ) axtarış nəticəsi ilə tanınıb, tam mətnləri oxunmayıb. AzTU-nun daxili qaydası əlimizdə yoxdur.

## 1. Qərarlar

**Sənəd**
1. Üç növ: `lab_work` (bir laboratoriya işi), `lecture_notes` (seçilmiş həftələrin konspekti), `guide` (metodik vəsait / dərs vəsaiti, fəsillərlə). Səbəb: universitetdə dərc vahidi budur.
2. `lecture_notes` üçün həftələr yaradılanda seçilir (biri, bir neçəsi, hamısı). Səbəb: müəllim konspekti hissə-hissə verir.
3. Bütün lab işlərini bir praktikum kimi birləşdirən çap V1-də yoxdur. Səbəb: tapşırıq sənədi lab işi səviyyəsində istəyir.
4. Sənəd yalnız dərc olunmuş sillabusu olan fənn üçün yaradılır (yoxsa 409 və sillabusa keçid). Səbəb: material sillabusa uyğun olmalıdır.
5. Sənəd sillabusun `version_id`-sini saxlayır. Yeni sillabus dərc olunsa xəbərdarlıq çıxır, blok yox. Səbəb: təsdiqlənmiş vəsait dərhal etibarsız olmur.
6. Dil: V1-də qaralama Azərbaycan dilindədir; mətn materialın dilində qalır. Səbəb: oflayn mühərrik tərcümə etmir.
7. Köçürmə: eyni kodlu əvvəlki fənndən müəllif öz sənədini yeni qaralama kimi köçürür. Səbəb: lab vəsaitləri illərlə işlədilir.

**Mənbə və AI**
8. Mənbə yalnız fənnin cari (əvəz olunmamış) materiallarıdır. FAQ materialı (tələbə sualları var) və bu modulun dərc etdiyi materiallar xaricdir. Səbəb: şəxsi məlumat və öz-özünə istinad olmasın.
9. Sillabusdakı ədəbiyyat yalnız istinad siyahısına düşür, ondan abzas «istinad» edilmir. Səbəb: kitabın mətni bizdə yoxdur.
10. Mənşə hər blokda serverdə saxlanır: `syllabus`, `material`, `ai`, `template`, `teacher`. İstinadı yalnız server yazır (`chunk_id`, başlıq, bölmə, səhifə, anchor).
11. `material`, `ai`, `template` blokları müəllim redaktə edənə və ya «Təsdiq edirəm» basana qədər işarəli qalır. Təqdimetmə işarəli blok və ya boşluq varsa bloklanır. Səbəb: UNESCO-nun generativ AI təlimatı — insan nəzarəti və açıqlama.
12. Boşluq ayrıca blokdur: «materialda yoxdur: müəllim yazmalıdır».
13. Oflayn mühərrik materialdan cümlələri olduğu kimi götürür (`engine.retrieve`), yenisini yazmır. Səbəb: uydurma mümkün deyil.
14. LLM yolu bölmə-bölmə işləyir (`slow=True`, bir sorğu = bir çağırış). Yalnız `ai.service`: `gate` (razılıq, büdcə, müəllimin gündəlik limiti), `reserve` (kanal `content`), `sender` (maskalama).
15. LLM abzası yalnız `[S#]` istinadı, mənbə ilə kifayət qədər söz üst-üstə düşməsi və bütün rəqəmlərinin həmin parçada olması ilə qəbul edilir. Əks halda atılır, yerinə oflayn nəticə və ya boşluq gəlir.
16. `injection()` işarələyən parça modelə göndərilmir, müəllimə göstərilir.
17. Təhlükəsizlik texnikası bölməsini LLM yazmır: yalnız material və ya boşluq. Səbəb: uydurulmuş təhlükəsizlik qaydası xəsarət verə bilər.
18. Audit: hər model çağırışı `ai_events`-ə (`kind='content'`, mətnsiz) və `audit`-ə yazılır. `ai.service`-ə bir funksiya əlavə olunur; tutor analitikasının bu növü saymadığı yoxlanır.
19. Tələbə məlumatı prompta düşmür: prompt yalnız sillabus və material parçalarından qurulur.

**Redaktor**
20. Blok növləri: `text` (mdLite), `table`, `formula` (mövcud `math.js` alt çoxluğu), `figure`, `questions`, `rubric` (classwork formatı).
21. Bir işçi nüsxə və dəyişməz versiyalar. Avtosaxlama işçi nüsxəyə `rev` ilə yazır (köhnə `rev` → 409). Versiya yaranır: «Versiya saxla», təqdimetmə, generasiya ilə bölmə əvəzindən əvvəl, sonuncudan 10 dəqiqə keçəndə.
22. Müqayisə: istənilən iki versiya, bölmə/blok üzrə.
23. Şəkil: PNG/JPG, classwork-un fayl yoxlaması ilə (`files.purpose='content'`, öz marşrutu). PDF-dən avtomatik çıxarma yoxdur.
24. Hər şəklin adı, alt mətni və mənbəyi məcburidir: «özümündür» / «kurs materialından» / «üçüncü tərəf» (müəllif, mənbə, lisenziya/icazə). Üçüncü tərəfdə müəllim icazəni təsdiq edir. Səbəb: müəlliflik hüququ; sistem icazəni yoxlaya bilməz.
25. Limitlər: sənəddə 60 bölmə, 500 blok, 512 KB; fəndə 100 sənəd.

**Müəlliflik və təsdiq**
26. Sənədi fənnin istənilən müəllimi yaradır; redaktəni yaradan və baş müəllim edir. Müəllif siyahısını baş müəllim fənn müəllimlərindən seçir.
27. Təqdim edən yalnız fənnin baş müəllimidir; təsdiq edən sillabusdakı əhatə ilə kafedra müdiridir (`syllabus.service.covers`). Səbəb: kafedra materialı kafedrada müzakirə edir.
28. Kafedra müdiri öz yazdığı və ya başçılıq etdiyi sənədi yalnız iclas protokolu ilə təsdiqləyir (sillabusdakı SA-1 qaydası).
29. Protokol nömrəsi və tarixi: `guide` üçün məcburi, digərlərində ixtiyari. Səbəb: dərs/metodik vəsait kafedra iclasının qərarı ilə tövsiyə olunur.
30. Rəyçilər (ad, elmi dərəcə, iş yeri) sistem istifadəçisi deyil, titul sahəsidir. `guide`-də ikidən az rəyçi xəbərdarlıqdır, blok deyil. Səbəb: say universitet qaydasından asılıdır, təsdiqlənməyib.
31. Elmi Şura və Nazirlik qrifi axını yoxdur, sistem «qrif» iddia etmir. Səbəb: bu, universitetdənkənar rəsmi prosedurdur.
32. Təsdiqdən sonra dərci baş müəllim edir. Səbəb: lab işinin açılma vaxtını müəllim seçir; akademik qeyd olmadığı üçün tədris hissəsi addımı lazım deyil.

**Çap və bağlantı**
33. Rəsmi görünüş Azərbaycan dilindədir: titul (nazirlik, universitet, fakültə, kafedra, ad, müəlliflər, rəyçilər, protokol, şəhər, il), mündəricat (səhifə nömrəsiz keçidlər), nömrəli bölmə, cədvəl, şəkil və düsturlar.
34. İstinadlar: mətndə `[n]`, sonda nömrəli siyahı: əsas ədəbiyyat, əlavə ədəbiyyat, istifadə olunan kurs materialları. Ədəbiyyat sillabusda yazıldığı kimi çap olunur.
35. Açıqlama (avtomat blok olubsa): «Bu sənədin hazırlanmasında süni intellekt köməkçisindən istifadə olunub; mətn müəllif tərəfindən yoxlanılıb və təsdiq edilib.»
36. QR yoxlaması yoxdur. Səbəb: tədris vəsaiti şəxsə verilən rəsmi sənəd deyil; həqiqiliyi titul, protokol və portaldakı versiya göstərir.
37. Təsdiqlənməmiş versiyanın çapında «LAYİHƏ» yazılır.
38. Dərc sənədi kurs materialı edir (`store.add_material`, `log_index`), yeni versiya `replaces_id` ilə köhnəni əvəz edir. Belə material materiallar ekranından silinmir və əvəz edilmir (409).
39. Tapşırığa bağlama: yalnız dərc olunmuş `lab_work`. Ya yeni **qaralama** tapşırıq (`classwork.service.create`, `draft=true`; son tarixi və komponenti müəllim seçir), ya da balı yazılmamış tapşırığa `edit`. Rubrika qiymətləndirmə bölməsindən gəlir; classwork qaydaları (cəm = maksimum bal, ilk baldan sonra donur) dəyişmir.
40. Test studiyası: bankda yalnız `mcq`, `tf`, `numeric` var, ona görə açıq nəzarət sualı köçürülmür. Sənədin istinad etdiyi parçalardan `engine.generate_questions` ilə `status='draft'` suallar yaradılır; müəllim studiyada təsdiqləyir. Nəzarət sualları sənəddə qalır.

## 2. Bölmə şablonları

- **lab_work:** məqsəd; qısa nəzəriyyə; avadanlıq və proqram təminatı; təhlükəsizlik; işin gedişi; ölçmə cədvəlləri; hesablamalar; nəzarət sualları; hesabata tələblər; qiymətləndirmə (rubrika).
- **lecture_notes** (hər həftə): mövzu və nəticələr; plan; əsas mətn; əsas anlayışlar; özünüyoxlama sualları.
- **guide:** ön söz; giriş; fəsillər (həftəlik mövzulardan, müəllim birləşdirir/ayırır): mətn, xülasə, suallar; lüğət (`engine.glossary`); ədəbiyyat.

Müəllim bölmə əlavə edir, sırasını dəyişir, silir. Silinmiş məcburi bölmə (məqsəd, işin gedişi, təhlükəsizlik, qiymətləndirmə / əsas mətn) təqdimetməni bloklayır.

## 3. Aktorlar və icazələr

| Kim | Nə edir | Əhatə |
|---|---|---|
| Baş müəllim | yaradır, redaktə, generasiya, təqdim, dərc, geri çəkmə, bağlama | öz fənni |
| Vahid müəllimi | yaradır, öz sənədini redaktə edir; fənnin digər sənədlərini oxuyur | aktiv vahidinin fənni |
| Kafedra müdiri | təqdim olunmuş və sonrakı versiyaları oxuyur, qeyd yazır, təsdiqləyir, qaytarır, dərcdən çıxarır | `covers` |
| Tələbə | dərc olunmuş versiyanı oxuyur, çap edir | yazıldığı fənn |
| Digərləri | bu modulun marşrutlarına çıxışı yoxdur; dərc olunmuş materialı mövcud materiallar ekranında görür | `course_access` |

Əhatədən kənar id mövcud olmayan id ilə eyni 404-ü verir. Fənndən çıxarılmış müəllim redaktə hüququnu itirir.

## 4. Vəziyyətlər və keçidlər

Status versiyadadır (sillabus modeli). Yeni işçi nüsxə dərc olunmuş versiyaya toxunmur.

| Addım | Keçid | Kim | Yoxlanır / bloklanır |
|---|---|---|---|
| yarat | → işçi nüsxə | müəllim | dərc olunmuş sillabus |
| təqdim | → `submitted` | baş müəllim | qapı (aşağıda) |
| təsdiq | `submitted` → `approved` | kafedra müdiri | son versiya; qapı; protokol (28, 29) |
| qaytar | `submitted`/`approved` → `returned` | kafedra müdiri | səbəb ≥ 3 simvol |
| dərc | `approved` → `published` | baş müəllim | son versiya; qapı; material yaradılır |
| dərcdən çıxar | `published` → `retracted` | baş müəllim, kafedra müdiri | səbəb; material və indeks silinir |
| əvəzlənmə | `submitted`/`approved` → `withdrawn` | sistem | yeni versiya təqdim olunanda |
| sil | qaralama → yox | yaradan, baş müəllim | yalnız heç vaxt təqdim olunmayıbsa |

Hər addım `BEGIN IMMEDIATE` və şərtli status dəyişikliyi ilə; ikinci klik 409. Əvvəlki `published` versiya yenisi dərc olunana qədər tələbədə qalır.

**Qapı (blok):** boşluq bloku; təsdiqlənməmiş blok; boş və ya çatışmayan məcburi bölmə; mənbəsiz şəkil; `lab_work`-də etibarsız rubrika; `guide`-də protokol (təsdiqdə).
**Xəbərdarlıq:** sillabus dəyişib; istinad etdiyi material əvəz olunub və ya silinib; sillabus nəticəsi heç bir bölmədə yoxdur; rəyçi azdır; açıq qeydlər var.

Sillabus nəticələri sənədə mətni dəyişdirilmədən, koduyla düşür.

## 5. Qeydlər və bildirişlər

Kafedra müdiri bölməyə qeyd yazır (mətni dəyişmir); baş müəllim «həll edildi» edir.

| Hadisə | Kimə |
|---|---|
| təqdim | fənni əhatə edən kafedra müdirləri |
| qeyd, qaytarma, təsdiq | baş müəllim və yaradan (öz hərəkəti özünə gəlmir) |
| dərc (ilk dəfə və ya dəyişiklik qeydi ilə) | fənnin tələbələri; vahid müəllimləri |
| dərcdən çıxarma | baş müəllim, yaradan, kafedra müdiri |
| sillabus dəyişib | ayrıca bildiriş yoxdur, sənəd siyahısında işarə |

Kanal: `store.notify`; push başlığı ümumi addır, mətn daxil edilmir.

## 6. Ekranlar

- Müəllim: NAV «Tədris materialları» → fənlər → sənədlər → redaktor (bölmə siyahısı, bloklar, mənbə paneli, AI işarələri, yoxlama siyahısı, versiyalar, müqayisə).
- Kafedra müdiri: «Materialların təsdiqi» növbəsi → oxuma, qeyd, qərar.
- Tələbə: ayrıca NAV yoxdur; fənnin materiallarında «Rəsmi görünüş» keçidi.
- 390 px, az/en/ru (`i18n/*/content-*.json`), a11y `SCREENS`, klaviatura ilə bölmə sıralaması.

## 7. Keyfiyyət və yoxlama

`tests/eval/content_az.jsonl` + `tools/eval_content.py` (oflayn, CI-də). Hədlər 100%:
- hər `material` cümləsi istinad etdiyi parçada hərfən var;
- mənbəsiz faktiki abzas yoxdur;
- materialda olmayan mövzu boşluq verir;
- sillabus nəticələri dəyişmədən qalır.

LLM yolunun çıxış yoxlaması saxta provayderlə test olunur.

## 8. Kodla uyğunluq (tikinti üçün)

- Başqa modullar yalnız `service.py` ilə; SQL `content/repo.py`-də; `domain.py`-də I/O yoxdur.
- Cədvəllər: `content_docs`, `content_versions`, `content_steps`, `content_notes`, `content_figures`, `content_links`.
- Lazım olan kiçik əlavələr: `ai.service` (content hadisəsi); classwork-un fayl saxlama keçidi və `PURPOSES`/yetim fayl təmizləməsi şəkilləri tanımalıdır; sual yazma dövrü `r_learning`-dən ortaq funksiyaya çıxır; materials DELETE/replace qoruması; `sw`/çap üçün `math.js` işlədən kiçik statik modul (CSP `'self'`).
- `INVENTORY`, `matrix.json`, `TRACED_WRITES`, `queryplan`, demo seed (bir lab işi: dərc olunmuş; bir konspekt: qaralama; lazımsa demo sillabusu dərc edilir).
- Dərc olunmuş sənəd institusional qeyddir: şəxs silinəndə sənəd və titul adı qalır, idarəetmə sütunları anonimləşir.

## Təsdiqlənməyənlər və risk

- Qrif qaydaları və Müəlliflik Qanununun maddələri oxunmayıb (sayt şəbəkədə bağlıdır). AzTU-nun titul forması və rəyçi sayı fərqli ola bilər.
- Oflayn qaralama materialın keyfiyyətindən asılıdır: zəif materialda çox boşluq olacaq.
- Söz üst-üstə düşməsi yoxlaması mənanın təhrifini tutmur; son nəzarət müəllim və kafedradır.
