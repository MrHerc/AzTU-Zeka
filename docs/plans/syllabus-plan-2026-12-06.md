## DÜZƏLİŞLƏR (kodla yoxlanıb, HEAD dc8ec9f)

1. **S1 qaydası rəyi bağlayır.** Hər saxlama yeni versiyadır (`service.py:103-122`). Müəllim göndərdikdən sonra qaralama saxlasa, «yalnız ən son versiya» qaydası göndərilmiş versiyanın təsdiqini bağlayır. Düzgün qayda belədir: qərar yalnız o versiyaya verilir ki, ondan sonra `submitted/approved/published` versiya yoxdur. Yeni `submit` isə əvvəlkiləri geri götürür.
2. **Əvəzlənən versiyaya `returned` yazmaq olmaz.** `returned`-u bunlar oxuyur: `answered_return` (`domain.py:399-404`), növbənin «qaytarılmış versiyadan fərq» sütunu, banner və `overview_state` (`domain.py:217`). Yeni `withdrawn` statusu lazımdır. `status` sütununda CHECK yoxdur (`0230_syllabus.sql:4-6`), ona görə miqrasiya lazım deyil.
3. **Tədris şöbəsinin əhatəsi yoxlanmır.** Bu, köhnə authz boşluğudur. `actions()` dept_head olmayan hər rolu «əhatə edir» sayır (`service.py:165`). Növbə bütün `approved` versiyaları verir (`service.py:232`). Nəticədə fakültə ilə məhdud `academic_office` qrantı (`builder.py:156-164`) istənilən fənni dərc edə və qaytara bilir.
4. **VERBS `domain.py`-a idxal oluna bilməz.** `domain.py` `zeka.legacy`-ni idxal etmir (`tests/unit/test_layers.py:10`). Siyahı `modules/syllabus/domain.py`-a köçməlidir, generator onu oradan oxuyur.
5. **`checks` formasının dəyişməsi UI-ni sındırır.** JS `untaught/unassessed/bloom` açarlarını oxuyur (`syllabus.js:34-46`, `:510`). Batch 1 tək push olunsa, Render-dəki ekran qırılır. Köhnə açarlar qalmalı, `items` əlavə olunmalıdır.
6. **«Nəticə boşdur» bloku heç vaxt işə düşmür.** `validate` 0 nəticəli sillabusu saxlamada rədd edir (`domain.py:59-60`).
7. **Sabitlər yanlış yerdədir.** `tenant`-da `hours_per_credit` yoxdur, generator 30-a düşür (`syllabus_gen.py:248`). Həftə sayı `timetable.weeks_expected`-dən gəlir (`tenant.py:28`). `checks()` krediti almır; onu çağıran yerlər `service.py:74,134`-dür.
8. **Bloklar C.2-dən asılıdır, amma S3-ün qəbulu onları artıq qəbul olunmuş sayır.** Bloklar minimal sillabus göndərən fixture-ları da sındırır: `test_a11y.py:42-66` (bir həftəlik plan) və sillabus dərc edən imtahan testləri (`test_exam_*.py`, `test_checkpoint_d*.py`).
9. **NO_TOPIC mətni bazada qalır** (`domain.py:244,355`; prod-da `drafts_work` onu saxlayır). S13 mətni dəyişsə, blok köhnə mətni də tanımalıdır.
10. **Xətalı sahəni vurğulamaq üçün backend yoxdur.** `validate` yalnız mesaj qaytarır (`domain.py:42-170`). Problemə `where` əlavə olunmalıdır.
11. **S7 lazımsız məhdudiyyət qoyur.** Göndərilmiş və dərc olunmuş versiya öz donmuş etiketlərini oxuyur (`service.py:214`, `:133`; `frameworks.py:336-338`). Əsl qüsur başqadır: hər müəllim etiket yaza bilir (`frameworks.py:277`), `can_map` də hər müəllimə `true`-dur (`frameworks.py:270`).
12. **S6-nın UI hissəsi yoxdur.** Siyasət `syllabus.service` vasitəsilə oxunmalıdır: legacy də modulun service-ini çağırır.
13. **S9-un faylları Batch 1-in siyahısında deyil.** Marşrut `timetable/routes.py:167`, məntiq `builder.py:598`-dədir; rol dəyişikliyi `matrix.json`-a da düşür. «Dərslər əl ilə yazılıb» mətni data-nın bilmədiyi səbəbi iddia edir. Əvəzində `published` bayrağı var (`builder.py:613`).
14. **«16-cı həftə» ofset xətasıdır.** Semestr 15.09.2026-da (çərşənbə axşamı) başlayır (`store.py:415-421`) və 15 həftə sürür (`store.py:592`). `week_no` isə bazar ertəsindən sayır (`timetable/domain.py:61-63`), ona görə son gün təqvim həftəsi 16-ya düşür. S13-ün «plan cədvəlin həftələrinə uyğun olsun» tələbi 16 sətir yaradar və S3-ün 15 həftə xəbərdarlığını işə salardı.
15. **Brauzer #13 plandan düşüb.** Kollokvium və təkrar həftələri tədrisdən çıxır (`syllabus_gen.py:268-276,291-293`), dərslər isə 15 həftə davam edir. Nəticədə 12 mövzu 45 dərsə uyğun gəlmir.
16. **N6 artıq yalnız lab saatı olan fənlərdə yaranır** (`syllabus_gen.py:204`). Əsl qüsur: `lec=None` olduqda nəticə son mühazirənin həftələrinə bağlanır (`domain.py:256`).
17. **Əvvəlki mətn auditindən qalan bəndlər plana düşməyib:** düstur şablonları (`syllabus_gen.py:43-60`), mövzuda başlıq prefiksi (`:306`), təsvirə yapışdırılan fakt cümləsi (`:332`), «Saxladıqdan sonra» (`syllabus.js:222`), «Yeni layihə» düyməsi (`:202`), «Cədvəlim» mətni və həftə günü (`:164-173`). Artıq düzəlib: N6 mətni, kollokvium ifadəsi, son həftə. Fənnin mənbəli `references` siyahısı ədəbiyyat üçün nəzərə alınmayıb.
18. **«TEXNIKI» xətası bütün rəsmi sənədlərdədir.** `docs.py:59` də `.upper()` işlədir. Bir yerdə düzəlməlidir (`AZ_UPPER`, `domain.py:24`). Üstəlik `docs.py:73-76` də «DEMO» yazısını şərtsiz qoyur.
19. **Telefon düzülüşü rəsmi sənədlərə də toxunar.** `.paper { width: 794px }` qaydası ortaqdır (`doc.css:10`).
20. **QR ünvanı sadalana bilir və qərarı aşır.** `/verify/syllabus/{cid}/{v}` ünvanı bütün fənləri bir-bir yoxlamağa imkan verir. SEC-8D5-1 sillabusu «universitet daxilində açıq sənəd» sayır (`checkpoint-f-addendum-2026-11-24.md:163-164`); mətnin ictimai olması yeni qərardır. Dərcdə təsadüfi kod yaranmalı, mövcud `LIMITS["verify"]` (`security.py:131`) işlədilməlidir.
21. **«Dil» və «tip» bazada yoxdur** (`courses` sütunları: `0001:9`, `0150`, `0151`, `0170`, `0200`, `0250`). Onları çapa yazmaq uydurma olar.
22. **Çapın dili C.8-dən asılıdır**, ona görə S11 qərardan əvvəl tikilə bilməz. «Cəmi» saxlanmış versiyada 100-dən fərqli ola bilməz (`domain.py:115-117`).
23. **Override qutusu `state()`-i oxumur.** Modal növbə elementini və versiyanı oxuyur (`syllabus.js:488-518`). Növbə hər səhifədə sabit sayda sorğu ilə qalmalıdır (`service.py:228-231`).
24. **«4 sorğu → 1» kodun yanlış oxunuşudur.** Saxlama artıq PUT cavabını işlədir (`syllabus.js:394-404`). Əvvəlcə vaxtı ölçmək lazımdır.
25. **S10-un qəbulunu yoxlamaq olmur, D-dəki `loadtest` əmri də sillabusa toxunmur** (`tools/loadtest.py:44`). Sillabus marşrutları `queryplan`-da yoxlanır (`tools/queryplan.py:103`).
26. **Əhatə hesabatındakı saylar qəsdən belədir.** Fənlərin hamısı sayılır, nəticələrdən yalnız oxuna bilənlər (`frameworks.py:336-345,383`, SEC-FW-2). «Eyni əhatə» tələbi fənləri gizlədərdi.
27. **İcmalda fənnə keçid yoxdur** (`syllabus.js:548-551`), ona görə monitorinq orada dayanır. Cədvəlin `table-wrap`-ında `tabindex`, `role` və ad yoxdur. Ekran SCREENS-ə əlavə olunan kimi a11y testi düşəcək.
28. **Bildiriş alıcılarını tapan köməkçilər artıq var:** `heads_of` (`timetable/repo.py:377`) və `timetable_office` (`:472`). Onlar `timetable.service` keçidi ilə çağırılmalıdır (`test_layers.py:58`). `timetable_office` fakültə ilə məhdud tədris şöbəsini buraxır.
29. **`office`-in DRAFT_ROLES-a əlavəsi qərarlaşmış axını dəyişir.** Batch-ı academic_office və dept_head başladır. Sahibin «saatlar təsdiqlənir → sillabus yazılır» sırası da planda yoxdur.
30. **Batch-lar toqquşur.** S5 `r_academy.py`-ı (Batch 2-nin faylı), S9 isə timetable modulunu dəyişir. Paralel Batch 2 və 4 i18n kataloqlarını eyni vaxtda yenidən yaradır. Testlərin ayrıca S14-ə atılması «hər batch-dan sonra yaşıl icra» qaydasına ziddir. Mövcud mətni dəyişmək `tools/i18n.py rename` tələb edir (S10 bildirişi, `syllabus.js:46`, Cədvəlim xəbərdarlığı).
31. **S8 yalnız backend-i əhatə edir:** redaktorda sahə və çapda sətir yoxdur.
32. **Miqrasiya nömrəsi `0251` olmalıdır** (Task 25-in növbəti faylı, CLAUDE.md qaydası).
33. **R15 üçün konkret düzəliş yoxdur.**

---

# SİLLABUS PLANI (HEAD dc8ec9f, düzəldilmiş)

Sahibin qərarları dəyişmir. Axın: müəllim layihə hazırlayır (və ya kafedra müdiri, tədris şöbəsi batch ilə) → göndərir → kafedra müdiri təsdiqləyir → tədris şöbəsi dərc edir. Dərc olunmuş sillabus universitet daxilində açıq sənəddir. Bir nəticədə bir Bloom feli olur. Köməkçi heç nə uydurmur. Zəng 80+10 dəqiqədir.

## A. HƏDƏF AXIN

**0. Girişlər.**
- Forma №3 saatları.
- «Cədvəlim»: dekanlığın təsdiqlədiyi vaxtlar və dərslər.
- Mühazirə materialları, reyestr və universitetin qiymətləndirmə sxemi.
- Hamısı `domain.initial`-da işlənir.
- Plan həftəsi tədris həftəsidir: `teaching_start`-dan sayılan 7 günlük blok. Təqvim həftəsi ilə qarışdırılmır.

**1. Avtomatik layihə.**
- Kim: `academic_office` və `dept_head`, hər biri öz əhatəsində. `office` yalnız C.11 təsdiqlənərsə.
- Ekran: `/syllabi/overview`, «Layihələri hazırla» düyməsi. Növbədə olanlar «hazırlanır N» kimi görünür.
- Job `syllabus.drafts` layihəni yazı kilidindən kənarda hesablayır, qısa yazı ilə saxlayır.
- Bildiriş layihədə nə olduğunu düzgün deyir. Mənbə yoxdursa, «məzmun lazımdır» bildirişi gedir.
- Müəllimin birbaşa yolu qalır: `/teacher/syllabus`, «Layihə hazırla».

**2. Birgə iş.**
- Baş müəllim bütün bölmələri redaktə edir. Etiketləri də yalnız o dəyişir.
- Kafedra müdiri, dekanlıq və tədris şöbəsi öz əhatəsində bölmələrə şərh yazır, versiyanı qaytarmadan. Şərh versiyaya və bölməyə bağlıdır.
- Müəllim şərhi «həll olundu» kimi işarələyir. Yeni şərh gələndə bildiriş alır.
- Unit müəllimi sillabusu oxuyur. Yazmağa cəhd etsə, 403 alır.

**3. Göndərmədən əvvəl yoxlama siyahısı.**
- Siyahı saxlanmış versiyanın `checks`-indən gəlir. Yalnız saxlanmış versiya göndərilir.
- Hər sətirdə kod, səviyyə (`block` və ya `warn`) və sahə var.
- Bloklar (C.2 təsdiqlənərsə):
  - nəticə heç bir dərsdə keçilmir;
  - nəticə qiymətləndirilmir;
  - həftənin mövzusu yer tutucudur;
  - bu günkü universitet qaydası pozulub.
- Xəbərdarlıqlar:
  - saat ≠ kredit × `hours_per_credit`;
  - plan `weeks_expected` həftəni örtmür;
  - nəticədə ölçülməyən fel var;
  - nəticədə birdən çox Bloom feli var;
  - əsas dərslik göstərilməyib;
  - Forma №3 ilə fərq var.

**4. Göndərmə.**
- Yalnız ən son versiya göndərilir (bu artıq var).
- Əvvəlki `submitted` və ya `approved` versiya `withdrawn` olur. Bu addım tarixçəyə yazılır.
- Kafedra müdiri bildiriş alır.

**5. Kafedranın təsdiqi.**
- Kim: `dept_head`, öz əhatəsində. Ekran: `/syllabi`.
- Qərar yalnız o versiyaya verilir ki, ondan sonra göndərilmiş, təsdiqlənmiş və ya dərc olunmuş versiya yoxdur. Əks halda 409 qayıdır. Yeni qaralama baxışı bloklamır.
- Qaytarmaq üçün ən azı 3 simvollu qeyd lazımdır. Təsdiq ayrıca təsdiq pəncərəsi ilə gedir.
- Fərq siyahısı köhnə və yeni dəyəri yan-yana göstərir.
- Tədris şöbəsi və müəllim bildiriş alır.

**6. Dərc.**
- Kim: `academic_office`, öz əhatəsində. Bu gün əhatə yoxlanmır.
- Dərcdən əvvəl bu günkü qaydalarla `validate` yenidən işləyir. Qayda pozulubsa, 409 qayıdır.
- Bal artıq qoyulubsa, override qutusu ilk ekranda görünür və səbəb tələb olunur. Səbəb yalnız auditdə qalır, bildirişə düşmür.
- Dərc kursu konfiqurasiya edir (bu artıq var). Yekun qiymətlər yenilənir, doğrulama kodu yaranır.
- Müəllim və unit müəllimləri bildiriş alır.

**7. Tələbə və çap.**
- Tələbə yalnız dərc olunmuş versiyanı görür (bu artıq var).
- Çapda bunlar olur:
  - fakültə, kafedra, semestr;
  - təsdiq bloku: hazırlayan, kafedra müdiri, dərc edən və tarixlər (`syllabus_steps`-dən);
  - imtahan minimumu;
  - «Kredit» etiketi;
  - dd.mm.yyyy formatında tarix.
- Dərc olunmuş versiyada QR var. QR doğrulama səhifəsini açır: kod, fənn, versiya, tarixlər və «qüvvədədir / əvəzlənib» vəziyyəti. Mətnin özü yalnız girişdən sonra açılır (C.12).
- «DEMO» yalnız demo rejimində yazılır. «TEXNİKİ» bütün sənədlərdə düzgün böyük hərflə yazılır.
- Telefonda üfüqi sürüşmə olmur. Çap A4 olaraq qalır.

**8. Semestr ortasında dəyişiklik.**
- Yeni versiya yeni qaralama kimi başlayır.
- Dərc olunmuş versiya qüvvədə qalır.
- İcmalda vəziyyət belə görünür: «Dərc olunub, yeni versiya hazırlanır».

**9. Növbəti semestrə köçürmə.**
- «Başqa sillabusdan köçür» qalır.
- Köçürülmüş versiya da yoxlama siyahısından keçir.

**10. Monitorinq.**
- İcmalı görənlər: `leader`, `academic_office`, `office`, `dept_head` (öz əhatəsi).
- Hər sətirdən sillabus açılır.
- Gözləmə günləri göstərilir. Hədd hələ qoyulmur.
- `/frameworks/coverage` fənn sayını və «nəticələri görünən fənn» sayını ayrıca yazır. Əhatə qaydası dəyişmir (SEC-FW-2).

## B. TİKİNTİ TAPŞIRIQLARI

Prioritet: **P0** bütövlük, **P1** axın və düzgünlük, **P2** keyfiyyət. Hər tapşırıq öz testi ilə gəlir. Mövcud Azərbaycan mətni yalnız `tools/i18n.py rename` ilə dəyişir.

### Batch 1. Backend axını
Fayllar: `modules/syllabus/{domain,service,repo,routes,frameworks}.py`, `modules/timetable/{service,builder,routes}.py`, `legacy/r_learning.py`, `legacy/r_academy.py` (yalnız marşrutun rolları), `legacy/syllabus_gen.py` (yalnız VERBS idxalı), `core/tenant.py`, `tests/security/matrix.json`. Miqrasiya yoxdur.

**S1 (P0, M). Köhnə versiya üzrə qərar.**
- `act` və `_actions`: `approve`, `publish`, `return` yalnız ondan sonra `submitted/approved/published` versiya olmayan versiyada işləyir. Əks halda 409 «Bu sillabusun yeni versiyası var» qayıdır.
- `submit` əvvəlki `submitted/approved` versiyaları `withdrawn` edir və `syllabus_steps`-ə `withdraw` addımı yazır (müəllimin id-si ilə).
- Yenilənəcək oxucular: `overview_state`, `STATUS_AZ` (`r_academy.py:186`), növbə (`pending` `withdrawn` versiyaları götürmür).
- `withdrawn` versiyada istənilən addım 409 «Bu sillabusun yeni versiyası var» qaytarır, 403 «rolunuza aid deyil» yox.
- Testlər:
  - (a) v3 göndərilib, v4 qaralama kimi saxlanıb → v3 təsdiqlənir.
  - (b) v3 və v4 göndərilib → v3 `withdrawn` olur, approve 409 qaytarır, v3 növbədə yoxdur.
  - (c) v3 təsdiqlənib, v4 göndərilib → v3 `withdrawn` olur, publish 409 qaytarır, v3 tədris şöbəsinin növbəsində yoxdur.

**S5 (P1, M). Rollar və vahid əhatə qaydası.**
- `_covers` `builder.covers(builder.scope_of(user), course)` olur. Bu qayda `act`, `actions` və `queue`-da `dept_head` və `academic_office` üçün eyni işləyir.
- `OVERVIEW_ROLES`-a `dept_head` əlavə olunur. `DRAFT_ROLES` C.11-ə qədər dəyişmir.
- `/syllabus/{cid}` marşrutunun rollarına `office` əlavə olunur. Dekanlıq eyni məlumatı artıq `/api/syllabi/{id}` ilə oxuyur (`journal/service.py:15`).
- Unit müəllimi `POST /draft`-da 403 alır. Save və copy artıq 403 qaytarır.
- Testlər:
  - fakültə ilə məhdud tədris şöbəsi başqa fakültənin fənnini nə dərc edə, nə də növbədə görə bilir;
  - `dept_head_covers` və `scope_of` demo qrantlarında eyni nəticə verir;
  - dekanlıq çap səhifəsini açır;
  - dept_head icmalı açır və batch-ı işlədir.

**S2 (P1, S). Bildirişlər.**
- `submit` → `heads_of(department, faculty)`.
- `approve` → `timetable_office` və fakültəni əhatə edən tədris şöbəsi.
- `publish` → müəllif, baş müəllim, unit müəllimləri.
- Hamısı `timetable.service` keçidi ilə çağırılır.
- `publish` bildirişində qeyd olmur. `return` bildirişi şərhi saxlayır.
- Test: hər addımda `notifications` sətri yaranır; publish mətnində override səbəbi yoxdur.

**S3 (P1, M). Qaydalar göndərmədə və dərcdə.**
- `domain.checks(data, tags, credits, rules)` köhnə açarları saxlayır və `items: [{id, level, where, text}]` əlavə edir.
- Səviyyələr bir cədvəldə saxlanır (`CHECK_LEVELS`). C.2-nin cavabına görə bir sətirlə dəyişdirilir.
- VERBS `domain.py`-a köçür. Bloom feli söz sərhədi ilə və hərf böyüklüyünə baxmadan sayılır.
- `tenant.DEFAULTS`-a `hours_per_credit` əlavə olunur (30, yoxlama ilə). Həftə sayı `timetable.weeks_expected`-dən gəlir.
- Yer tutucu yoxlaması həm köhnə, həm yeni `NO_TOPIC` mətnini tanıyır.
- `submit` bloklu versiyanı rədd edir. `publish` bu günkü `tenant.load` ilə `validate`-i və blokları yenidən yoxlayır.
- `validate` problemi `where` ilə qaytarır (məsələn, `plan.3.topic`). API-nin 400 mətni dəyişmir.
- Minimal sillabus göndərən fixture-lar ortaq köməkçiyə keçir.
- Testlər:
  - hər qayda üçün vahid test;
  - yer tutuculu versiya göndərilmir (C.2 təsdiqlənərsə);
  - imtahan çəkisi dəyişəndən sonra dərc 409 qaytarır;
  - `where` düzgün sahəni göstərir.

**S6 (P1, S). Dərcdən sonra tutor siyasəti.**
- `PUT /api/courses/{id}/tutor` dərc olunmuş `ai_policy`-dən geniş rejimi 400 ilə rədd edir:
  - `forbidden` → yalnız `socratic`, kilidli;
  - `limited` → `explain` olmur.
- Siyasət `syllabus.service`-də yeni keçid funksiyası ilə oxunur.
- Test: icazəsiz rejim 400 qaytarır; dərc olunmamış fənnin davranışı dəyişmir.

**S7 (P1, S). Etiketlər.**
- `set_outcome` və `can_map` `may_write` tələb edir, yəni yalnız baş müəllim. Status üzrə məhdudiyyət qoyulmur: göndərilmiş versiya öz donmuş etiketlərini oxuyur.
- Test: unit müəllimi etiket yaza bilmir, onun üçün `can_map=false`.

**S8 (P2, S). Məqsəd sahəsi.**
- JSON-a `aim` (≤1000) əlavə olunur. O, `diff` sırasına və köçürməyə daxildir.
- Köhnə versiyalar `aim` olmadan oxunur.
- Çap sətri Batch 2-də, redaktor sahəsi Batch 4-də.

**S9 (P2, S). Cədvəlim, icmal, əhatə.**
- `/api/timetable/courses/{id}/mine`: əhatəsindəki `dept_head`, `office` və `academic_office` baş müəllimin vaxtlarını və dərslərini oxuyur. Hər dərsə `teaching_week` əlavə olunur.
- `overview_state`-ə `revising` vəziyyəti («Dərc olunub, yeni versiya hazırlanır») əlavə olunur: `OVERVIEW`, `STATE_LABEL`, CSV.
- İcmal `drafts_pending` qaytarır.
- Əhatə hesabatı `readable_courses` qaytarır.
- Növbə elementinə `graded` əlavə olunur: bütün səhifə üçün bir sorğu.

**S10 (P2, S). Batch növbəsi.**
- `drafts_work` `draft()`-ı tranzaksiyadan kənarda hesablayır. Sonra `BEGIN IMMEDIATE` açır, `draftless`-i yenidən yoxlayır və saxlayır.
- Bildiriş mətni `rename` ilə dəyişir: «köməkçi nəticələr, plan və qiymətləndirmə ilə ilk layihəni hazırladı».
- Test: əvəzlənmiş `build_syllabus` çağırılanda `c.in_transaction` false-dur; heç bir fənn iki dəfə layihə almır.

### Batch 2. Şərhlər, çap, doğrulama (Batch 1-dən sonra)
Fayllar: `backend/migrations/0251_syllabus_notes.sql`, `modules/syllabus/{repo,service,routes}.py`, `modules/identity/repo.py` (INVENTORY), `docs/privacy/data-inventory.md`, `legacy/r_academy.py`, `legacy/docs.py`, `legacy/r_services.py` (lazım olarsa), `frontend/css/doc.css`, `tests/security/matrix.json`.

**Miqrasiya 0251:**
- `syllabus_notes(id, course_id, version_id, section, item, author_id, text, created_at, resolved_by, resolved_at)` və `(course_id, version_id)` indeksi.
- `syllabus_versions.verify_code` sütunu və onun unikal indeksi.

**S4 (P1, M). Bölmə şərhləri.**
- Marşrutlar: `GET/POST /api/syllabi/{id}/notes` və `POST /api/syllabi/{id}/notes/{nid:int}/resolve`.
- Əhatəsindəki `dept_head`, `office` və `academic_office` şərh yazır. Baş müəllim oxuyur və həll edir. Unit müəllimi yalnız oxuyur.
- Əhatədən kənar sorğu 404 alır. Mətn 2–1000 simvoldur, `Lit` ilə göstərilir. Hər şərh audit sətri yazır.
- INVENTORY və `data-inventory.md`-yə `author_id`, `resolved_by`, `text` əlavə olunur.
- Testlər: əhatə, həll, bildiriş, `test_privacy.py`, `test_authz_matrix.py`.

**S11 (P1, L). Çap və doğrulama.**
- QR yalnız dərc olunmuş versiyada olur. Kod dərcdə yaranır. Ünvan `--public-url` ilə mütləq yazılır.
- `GET /verify/syllabus/{code}` (`auth=False`, `LIMITS["verify"]`) kodu, fənni, versiyanı, dərc tarixini və «qüvvədədir / əvəzlənib» vəziyyətini göstərir. Naməlum kod 404 alır. Mətn göstərilmir (C.12).
- Təsdiq bloku `syllabus_steps`-dən qurulur. İmtahan minimumu `tenant`-dan gəlir.
- «Kredit (AKTS)» → «Kredit». Tarix `docs.dmy` ilə yazılır. Emoji və ikiqat iki nöqtə silinir.
- Fakültə, kafedra və semestr yazılır. Dil və tip yazılmır, çünki bazada yoxdur.
- Bir `az_upper` köməkçisi həm `docs.py:59`-da, həm `r_academy.py:236`-da işlədilir.
- «DEMO» yalnız demo rejimində yazılır. Rəsmi sənədlərdəki `docs.py:73-76` yazısı C.16-ya qədər qalır.
- Mobil CSS yalnız `.paper.syllabus` üçündür, `@media screen` daxilində.
- Etiketlərin dili C.8-dən sonra həll olunur.
- Testlər:
  - dərc olunmuş versiyada `svg` var, qaralamada yoxdur;
  - prod rejimində «DEMO» yoxdur;
  - arayışın başlığında «TEXNİKİ» yazılır;
  - doğrulama 404 və 429 qaytarır;
  - 390 px-də `scrollWidth ≤ 390`.

### Batch 3. Generator (Batch 2 ilə paralel)
Fayllar: `legacy/syllabus_gen.py`, `modules/syllabus/domain.py` (`initial`, `_links`), `tests/integration/test_syllabus_assistant.py`.

**S13 (P1, M). Generatorun mətni.**
- Düstur çərçivələri silinir. Nəticə fəsil başlığından qurulur. Düstur yalnız mötərizədə qala bilər.
- Qlossari sözlərindən nəticə qurulmur.
- N6 «Laboratoriya işi» olan həftələrə bağlanır.
- Həftə mövzusu başlıq prefiksini təkrarlamır.
- Fəaliyyət həftənin öz saatlarından qurulur.
- Təsvirə fakt cümləsi yapışdırılmır, çünki kredit başlıqdadır.
- C.13 təsdiqlənərsə, kollokvium tədris həftəsinin fəaliyyəti olur və həftə öz mövzusunu saxlayır.
- Fənnin `references` siyahısı «əlavə» ədəbiyyat kimi təklif oluna bilər: mənbəlidir, uydurma deyil.
- Golden testlər (ELM-2105, KOMP-1102, İNG-1105):
  - heç bir nəticədə «düsturunu», «terminlərini», «terminlərinin» yoxdur;
  - N6 həftələri lab həftələrinin alt çoxluğudur;
  - tədris həftələrinin fəaliyyətləri hamısı eyni deyil;
  - mənbəsiz həftədə NO_TOPIC qalır.

### Batch 4. Frontend (Batch 2 və 3-dən sonra)
Fayllar: `frontend/js/syllabus.js`, `frontend/js/shell.js`, müəllimin tutor ekranı, `frontend/css/m-*.css`, `tests/integration/test_a11y.py`, `tests/e2e/a11y.js`.

**S12 (P1, L). Redaktor və ekranlar.**
- Yoxlama siyahısı `checks.items`-dən qurulur, hər sətir sahəyə keçid verir. Xətalı sahə `where` ilə vurğulanır, köhnə toast bağlanır.
- Boş nəticə vəziyyəti: «material yoxdur» mətni və boş N1 sətri. Bir «Layihə hazırla» düyməsi qalır, ikincisi «Layihəni yenidən hazırla» olur.
- «Saxladıqdan sonra» əvəzinə: «Çərçivə bəndləri saxlanandan sonra seçilir».
- Şərh paneli (S4) və məqsəd sahəsi (S8).
- Müəllimin qaytarma banneri son qaytarılmış versiyanın qeydini göstərir.
- «Bundan davam et» itəcək etiketləri əvvəlcədən göstərir.
- Təsdiq pəncərəsi təsdiq soruşur. `diffList` köhnə və yeni dəyəri göstərir. «İlk dərc» yalnız dərc olunmuş versiya olmayanda yazılır.
- `graded` olanda override qutusu ilk ekranda görünür.
- Batch düyməsi `drafts_pending`-i göstərir.
- İcmal: `dept_head` üçün nav bəndi; sətirdən sillabus açılır; `table-wrap`-a `tabindex="0"`, `role="region"` və ad verilir.
- Cədvəlim: müqayisə `teaching_week` ilə aparılır; həftə günü göstərilir; mətnlər `rename` ilə dəyişir; izah `published` bayrağına görə verilir.
- Tutor ekranı icazəsiz rejimləri bağlı göstərir (S6).
- `/teacher/syllabus` müəllim olmayanı `/syllabi`-yə yönləndirir (R15).
- Telefonda səhifə məsləhəti yazı sahəsini örtmür.
- Saxlamanın vaxtı əvvəlcə ölçülür. Hədəf: PUT-un server vaxtı 1 s-dən az.

**Ardıcıllıq:** Batch 1 → (Batch 2 ‖ Batch 3) → `i18n extract`, tərcümə və `build` bir dəfə → Batch 4 → `i18n` yenidən.

**Etməyəcəyimiz:**
- R8 (`tools/policies`).
- R13: əvəzlənmə `MAX(version)` ilə hesablanır.
- P3–P5: `queryplan` onları keçir.
- Növbədəki admin sətirləri.
- `timetable-prep.js` mətnləri: sillabusun xaricindədir.

## C. SAHİBDƏN GÖZLƏNİLƏN QƏRARLAR

1. **Kafedra müdiri sillabusu birbaşa redaktə etsinmi?** (a) yalnız şərh, (b) ko-müəllif kimi. Tövsiyə: (a), pilotdan sonra (b).
2. **Göndərmədə sərt bloklar olsunmu?** Tövsiyə: bəli, bloklasın. S3 səviyyələri bir cədvəldə saxlayır.
3. **Saat ≠ kredit × 30 olanda nə olsun?** Tövsiyə: xəbərdarlıq, çünki ECTS Guide həcmi təxmini sayır.
4. **Minimum ədəbiyyat və nəticə sayı.** Tövsiyə: universitet parametri, defolt 0 və 1.
5. **Batch-da əvvəlki semestrin dərc olunmuş sillabusu varsa, köçürülsünmü?** Tövsiyə: bəli, köçürülsün.
6. **Dərcdə tələbələrə bildiriş getsinmi?** Tövsiyə: yalnız dəyişiklik qeydi yazılıbsa və bal varsa.
7. **Mərhələ müddətləri.** Tövsiyə: hələlik yalnız gözləmə günləri göstərilsin.
8. **Çapın dili.** Tövsiyə: etiketlər seçilmiş dildə, məzmun müəllifin dilində. Sillabus rəsmi sənəd sayılırsa, yalnız Azərbaycan dili.
9. **Kafedra iclasının protokol nömrəsi.** Tövsiyə: təsdiqdə könüllü sahə, çapda görünsün.
10. **Başlıq sahələri.** Bazada fakültə, kafedra, semestr və ixtisas var. Dil, tip, əlaqə və qəbul saatları yoxdur. Tövsiyə: olmayanları əlavə etməmək.
11. **Dekanlıq batch layihəsini başlada bilsinmi?** Qərarlaşmış axında batch-ı tədris şöbəsi və kafedra müdiri başladır. Tövsiyə: hələlik yox; dekanlıq icmalı görür və şərh yazır.
12. **Doğrulama səhifəsi nə göstərsin?** (a) yalnız vəziyyət və metadata, (b) mətnin özünü ictimai. SEC-8D5-1 «universitet daxilində» deyir. Tövsiyə: (a).
13. **Kollokvium tədris həftəsini əvəz edir, yoxsa həftənin fəaliyyətlərindən biridir?** Dərslər 15 həftə gedir. Tövsiyə: fəaliyyət olsun; tədris şöbəsi təsdiqləsin.
14. **«Saatlar təsdiqlənir → sillabus yazılır» sırası nə qədər sərt olsun?** Tövsiyə: blok qoyulmasın; icmal və batch təsdiqlənməmiş vaxtları göstərsin.
15. **Ölçülməyən fellərin və Bloom fellərinin siyahısı.** Tövsiyə: siyahını tədris şöbəsi təsdiqləsin; o vaxta qədər yalnız xəbərdarlıq.
16. **Prod-da rəsmi sənədlərdəki «DEMO — hüquqi qüvvəsi yoxdur» yazısı.** ASAN İmza gələnə qədər hansı mətn yazılsın? Tövsiyə: «Elektron imza ilə təsdiqlənməyib».

## D. YOXLAMA

**Testlər (hər tapşırığın öz testi):**
- S1: üç hal; `withdrawn` versiya növbədə yoxdur.
- S5: fakültə ilə məhdud tədris şöbəsi; `dept_head_covers ≡ scope_of`; dekanlığın çap səhifəsi; dept_head icmalı və batch.
- S2: üç bildiriş; override səbəbi mətndə yoxdur.
- S3: hər qayda; dərcdə qaydanın dəyişməsi; `where`.
- S6 və S7: icazəsiz rejim 400 qaytarır; unit müəllimi etiket yaza bilmir.
- S10: `in_transaction`; ikinci layihə yaranmır.
- S4: əhatə, həll, məxfilik inventarı.
- S11: QR; doğrulama 404/429; prod-da «DEMO» yoxdur; «TEXNİKİ».
- S13: golden nümunələr.

**Komandalar:**
- `python tests/security/test_authz_matrix.py`, sonra fərqə baxmaq və `python -m pytest tests/security -q`.
- `python -m pytest -q` (tam dəst, təxminən 13 dəq).
- `ruff check . && mypy`.
- `for f in frontend/js/*.js; do node --check "$f"; done`.
- `python tools/i18n.py extract`, tərcümə, sonra `build`, `stats` (100%) və `lint` (yeni tapıntı olmamalıdır).
- `python tools/queryplan.py --dataset university`. Növbə, icmal (dept_head ilə), şərhlər və doğrulama marşrutları `tools/queryplan.py`-yə və `tests/load/test_query_plans.py`-yə əlavə olunur. `loadtest` sillabusu yoxlamadığı üçün istifadə olunmur.
- `python backend/manage.py migrate` həm təmiz, həm mövcud bazada; `status` dəyişmiş checksum göstərməməlidir.
- a11y: SCREENS-ə `syllabus-overview` (dept_head, cədvəl düzələndən sonra) və `syllabus-verify` əlavə olunur; 1280 və 390 px, açıq və tünd tema.

**Brauzer ssenarisi** (`sylwalk/w/` skriptləri):
- Rollar: rauf, kafedra, tedris, nigar, aysel, rektorluq, admin. Günel `POST /api/auth/demo {role:"teacher", user:…}` ilə daxil olur.
- Dillər: az, en, ru. Ölçülər: 1440 və 390 px.
- Axın:
  1. layihə → yoxlama siyahısı → şərh;
  2. göndər → qaytar → düzəlt;
  3. v3 göndərilib, v4 qaralama → v3 təsdiq;
  4. v4 göndər (v3 `withdrawn` olur) → təsdiq;
  5. dərc (override ilə) → tələbə → çap → QR → doğrulama.
- Əlavə hallar: ELM-2206 boş layihə; İNG layihəsi; fakültə ilə məhdud tədris şöbəsi.
- Qəbul şərtləri:
  - JS xətası yoxdur;
  - hər 4xx gözlənilən rədddir;
  - Cədvəlimdə «16-cı həftə» xəbərdarlığı yoxdur;
  - çap 390 px-də üfüqi sürüşmür.

**Commit:** hər batch-dan sonra tam dəst yaşıl keçəndə işçi budağa commit və push. `main` və tag üçün sahibdən soruşulur.

**Yoxlanmayan və qalan risk:**
- Heç bir kod və ya test işlədilmədi. Düzəlişlər yalnız faylların oxunmasına əsaslanır.
- Arayışlarda da «TEXNIKI» çıxdığı `docs.py:59`-un oxunuşundan çıxarılıb. Ekranda baxılmayıb.
- Saxlamanın 1,2–2,1 saniyəsinin hara getdiyi ölçülməyib.
- `dept_head_covers ≡ scope_of` yalnız oxunuşa görə eyni görünür (hər ikisi `users.department_id` və `role_grants` oxuyur). Bunu test təsdiqləməlidir.
- S1 və S3 mövcud testlərin bir hissəsini dəyişəcək. Neçə testə toxunacağı hesablanmayıb.
- Qərar 348, AzTU şablonu və Əmr 1060-ın mətni təsdiqlənməyib. Ona görə saat-kredit qaydası xəbərdarlıq olaraq qalır.
