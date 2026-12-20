# Sillabus proqramı: qərarlar və axın strukturu

Əsas: `docs/plans/syllabus-plan-2026-12-06.md` (HEAD 810d54e). Qərarlar real universitet təcrübəsinə (ECTS Guide: iş yükü təxmindir, öyrənmə nəticələri ölçülə bilən olmalıdır; Bloom/EQF; kafedra təsdiqi, dekanlıq/tədris şöbəsi nəzarəti) və SEC-8D5-1-ə söykənir.

## 1. Qərarlar (hər biri bir sətir səbəblə)

| # | Məsələ | Qərar | Səbəb |
|---|---|---|---|
| C1 | Kim redaktə edir | Yalnız baş müəllim. Kafedra müdiri, dekanlıq (`office`), tədris şöbəsi öz əhatəsində bölmələrə şərh yazır, qaytarmadan | Müəllif məsuliyyəti bir nəfərdədir; rəyçi mətni yazsa, öz rəyini özü təsdiqləmiş olur |
| C2 | Sərt bloklar | Göndərmədə və dərcdə: nəticə tədris olunmur, qiymətləndirilmir, həftə mövzusu yer tutucudur, bu günkü universitet qaydası pozulub | Akkreditasiyada nəticə-tədris-qiymətləndirmə uyğunluğu (constructive alignment) məcburidir |
| C3 | Saat ≠ kredit × `hours_per_credit` | Xəbərdarlıq; `tenant.DEFAULTS.hours_per_credit = 30` | ECTS həcmi 25–30 saat aralığı kimi təxmin sayır |
| C4 | Minimum nəticə / ədəbiyyat | Parametrlər `syllabus.min_outcomes=1`, `syllabus.min_literature=0`; ədəbiyyat sayı 0-dan böyükdürsə blokdur | Universitet özü sərtləşdirir, kod dəyişmir |
| C5 | Batch layihə | Eyni kodlu fənnin əvvəlki semestrdə dərc olunmuş sillabusu kopyalanır (mənbə: `_earlier_offering`); yoxdursa generator | Praktikada sillabus ildən-ilə təzələnir, sıfırdan yazılmır |
| C6 | Dərc bildirişi | İlk dərc: yalnız işçilər. Dərc olunmuşu əvəz edən: qeyd (note) yazılıbsa, kursa yazılmış tələbələr də | Tələbə dəyişiklikdən xəbərdar olmalıdır, ilk dərc isə «dəyişiklik» deyil |
| C7 | Mərhələ müddətləri | Yalnız icmalda gözləmə günləri; hədd və xatırlatma yoxdur | Müddəti universitet hələ təyin etməyib |
| C8 | Çapın dili | Rəsmi sənəd: etiketlər həmişə Azərbaycan dilində (`S(text,"az")`), məzmun müəllifin dilində | Sillabus kafedra protokoluyla təsdiqlənən rəsmi sənəddir (docs.py ilə eyni qayda) |
| C9 | Protokol | Təsdiqdə könüllü `protocol_no` (≤40), `protocol_date`; çapda təsdiq blokunda | Kafedra iclasının protokolu real təsdiq sübutudur |
| C10 | Başlıq sahələri | Yalnız bazada olanlar: fakültə, kafedra, semestr, ixtisas, kredit. Dil, tip, əlaqə yoxdur | Uydurma məlumat rəsmi sənədə düşməməlidir |
| C11 | Dekanlıq batch | Başlatmır; icmalı görür, şərh yazır | Layihəni tədris şöbəsi və kafedra müdiri başladır (qərarlaşmış axın) |
| C12 | Doğrulama səhifəsi | `GET /verify/syllabus/{code}`: kod, fənn, versiya, dərc tarixi, «qüvvədədir / əvəzlənib»; mətn yoxdur; `LIMITS["verify"]`; təsadüfi 12 simvollu kod | SEC-8D5-1 sillabusu «universitet daxilində» açıq sayır; ictimai mətn yeni qərar olardı |
| C13 | Kollokvium | Tədris həftəsinin fəaliyyətidir, həftə öz mövzusunu saxlayır | Dərslər 15 həftə davam edir; kollokvium dərsi əvəz etmir |
| C14 | Təsdiqlənməmiş vaxtlar | Bloklamır; icmal və «Cədvəlim» göstərir | Saatlar və sillabus paralel hazırlana bilər; blok axını dondurar |
| C15 | Felin siyahısı | Ölçülməyən fel və bir nəticədə ikinci Bloom feli: xəbərdarlıq; siyahı `domain.py`-dadır, tədris şöbəsi təsdiq edənə qədər blok olmur | Azərbaycan dilində felin ölçülə bilməsi mübahisəlidir; yanlış blok zərərlidir |
| C16 | Prod damğası | Prod: «Elektron imza ilə təsdiqlənməyib»; demo: «DEMO». `docs.py` və sillabus eyni funksiyadan | Prod-da «DEMO» yalan olardı, imza yoxdur |
| C17 | Məzmunu olmayan fənn (Q-1, qəbul 2026-12-20) | Batch cavabı layihə alacaq və məzmun gözləyən fənləri ayrıca sayır. İş bitəndə batch-ı başladan şəxsə nəticə bildirilir. Fənn icmalda «Məzmun gözlənilir» olur. Material, əvvəlki dərc və ya baş müəllim dəyişməyincə təkrar növbəyə düşmür, kimsə yenidən xəbər almır (`syllabus_draft_waits`, 0255) | Tədris hissəsi vəd olunmayan layihəni gözləməməlidir; eyni xəbərdarlığın təkrarı müəllim üçün səs-küydür |

Planın özündən qalan açıq qərarlar:

| Məsələ | Qərar | Səbəb |
|---|---|---|
| Əvəzlənən versiyanın statusu | Yeni `withdrawn` (`status`-da CHECK yoxdur); proqramdan əvvəl yazılmış əvəzlənmiş sətirləri `store.init()` bir dəfə çevirir, `withdraw` addımı ilə (`service.withdraw_superseded`; SQL miqrasiyası boş bazada da `sqlite_sequence`-ə yazardı; rəy 2026-12, SYL-R3) | `returned`-u `answered_return` və banner oxuyur |
| Hansı versiyaya qərar verilir | Yalnız ondan sonra `submitted/approved/published` versiya olmayan versiyaya; əks halda 409 | Yeni qaralama göndərilmişi bloklamamalıdır |
| Tədris şöbəsinin əhatəsi | `builder.covers(builder.scope_of())` — dept_head və academic_office üçün eyni | Fakültə ilə məhdud qrant hazırda hər fənni dərc edə bilir |
| Köhnə `checks` açarları | Qalır, `items` əlavə olunur | Batch 1 tək push olunanda UI sınmasın |
| Dərcdə yenidən yoxlama | `validate` + bloklar bu günkü `tenant.load` ilə | Qayda dəyişibsə köhnə qəbul etibarsızdır |
| Bal varkən dərc | Override qutusu ilk ekranda; səbəb yalnız auditdə, bildirişdə yox | Şəxsi/qiymət məlumatı bildirişə sızmasın |
| Dərcdən sonra tutor | İcazədən geniş rejim 400 | Sillabusun AI siyasəti məcburi olmalıdır |
| Etiket yazmaq | `may_write` (baş müəllim); `can_map` eyni | Hazırda hər müəllim yaza bilir (`frameworks.py:277`) |
| Plan həftəsi | `teaching_start`-dan 7 günlük blok; `week_no` (bazar ertəsi) ilə qarışdırılmır; «Cədvəlim» `teaching_week` ilə müqayisə edir | 16-cı həftə xətasının kökü |
| Fənnin `references` | «Əlavə ədəbiyyat» kimi təklif olunur | Mənbəlidir |
| Rəy bildirişi | `return` bildirişi qeydi saxlayır, `publish` saxlamır | Yuxarıdakı məxfilik |
| i18n | `i18n/en|ru/syllabus-*.json`; mövcud mətn yalnız `rename` ilə | CLAUDE.md |
| Miqrasiyalar | 0251 (şərhlər + `verify_code`), 0252 (`syllabus_versions.protocol_no/protocol_date`), 0253 (dərc olunmuş versiyanın qərarı — `decided_at/decided_by/note` — triggerlə, SEC-SYL-1), 0255 (məzmun gözləyən fənlər, C17) | 0251–0259 aralığı |

## 2. Aktorlar və əhatə

- **Baş müəllim** (`courses.teacher_id`): yazır, saxlayır, göndərir, şərhi həll edir, etiketləri qoyur.
- **Unit müəllimi**: oxuyur; yazma/şərh/etiket 403.
- **Kafedra müdiri** (`dept_head`): öz əhatəsində batch başladır, şərh yazır, təsdiq edir/qaytarır.
- **Tədris şöbəsi** (`academic_office`): öz əhatəsində batch başladır, şərh yazır, dərc edir/qaytarır.
- **Dekanlıq** (`office`): oxuyur, çap səhifəsini açır, şərh yazır; batch və qərar yoxdur.
- **Rəhbərlik** (`leader`): icmal və çap, oxu.
- **Admin**: addım atmır (e-xidmət qaydası ilə eyni).
- **Tələbə**: yalnız dərc olunmuş versiya.
- Əhatə: hər yerdə `builder.covers(builder.scope_of(user), course)`; kənar id 404.

## 3. Vəziyyətlər

```
draft ──submit──► submitted ──approve──► approved ──publish──► published
  ▲                  │ return               │ return
  └──── returned ◄───┴──────────────────────┘
submitted/approved ──(yeni submit)──► withdrawn   (yalnız köhnə versiyalar)
published ──(yeni versiya dərc)──► əvəzlənib (status qalır, verify «əvəzlənib»)
```

- Hər saxlama yeni `draft` versiyadır. Dərc olunmuş versiya qüvvədə qalır; icmalda: «Dərc olunub, yeni versiya hazırlanır» (`revising`).
- `withdrawn` versiyada istənilən addım 409 «Bu sillabusun yeni versiyası var».

## 4. Axın və yoxlamalar

1. **Layihə.** `academic_office`/`dept_head` icmalda «Layihələri hazırla» → `/api/syllabi/overview/{term}` növbəyə yazır, job `syllabus.drafts` yazı kilidindən kənarda hesablayır, sonra `BEGIN IMMEDIATE` ilə `draftless`-i yenidən yoxlayıb saxlayır (bir fənn iki layihə almaz). Mənbə: C5. Mənbə yoxdursa «məzmun lazımdır» bildirişi. Müəllimin birbaşa «Layihə hazırla» yolu qalır.
2. **Redaktə.** Baş müəllim saxlayır (`validate` → `where` ilə problem). Şərhlər: `GET/POST /api/syllabi/{id}/notes`, `.../resolve`; mətn 2–1000, `Lit`; versiyaya və bölməyə bağlı; əhatədən kənar 404; audit sətri. Yeni şərh → baş müəllimə bildiriş.
3. **Yoxlama siyahısı.** `domain.checks(data, tags, credits, rules)` → köhnə açarlar + `items:[{id,level,where,text}]`; `CHECK_LEVELS` cədvəli. Bloklar: C2. Xəbərdarlıqlar: C3, plan `weeks_expected`-i örtmür, C15, ədəbiyyat/dərslik yoxdur (C4 sərtləşdirmir), Forma №3 fərqi.
4. **Göndərmə.** Yalnız ən son saxlanmış versiya. Blok varsa 409/400 (siyahı ilə). Uğurda: etiketlər donur, əvvəlki `submitted/approved` → `withdrawn` + `syllabus_steps` `withdraw` addımı. Bildiriş: `timetable.service.heads_of(department, faculty)`.
5. **Kafedra qərarı.** `dept_head`, əhatəsində, yalnız cari versiyada. Qaytarma: qeyd ≥3 simvol. Təsdiq: təsdiq pəncərəsi, könüllü protokol (C9), fərq siyahısı köhnə/yeni. Bildiriş: təsdiq → `timetable_office` və fakültəni əhatə edən tədris şöbəsi (yalnız əhatə daxilində); qaytarma → müəllif, qeydlə.
6. **Dərc.** `academic_office`, əhatəsində (yeni yoxlama). `validate` + bloklar bu günkü qaydalarla; pozulubsa 409. Bal varsa override + səbəb. Uğurda: `publish_course`, `refresh_finals` (journal.service), `verify_code` yaranır, tutor siyasəti kilidlənir. Bildiriş: müəllif, baş müəllim, unit müəllimləri; C6-ya görə tələbələr. Qeyd bildirişə düşmür.
7. **Çap və doğrulama.** `/syllabus/{cid}`: `office` rolu əlavə; tələbə yalnız dərc olunmuş; QR yalnız dərc olunmuşda; təsdiq bloku `syllabus_steps`-dən (hazırlayan, müdir, dərc edən, tarixlər, protokol); `az_upper` ortaq («TEXNİKİ»); damğa C16; mobil CSS yalnız `.paper.syllabus` `@media screen`.
8. **Monitorinq.** İcmal rolları: leader, academic_office, office, dept_head (öz əhatəsi); sətir fənnə keçid verir; gözləmə günləri (C7); `/frameworks/coverage` `courses` və `readable_courses` ayrıca (SEC-FW-2 dəyişmir).

## 5. Koda uyğunluq (tikilə bilərlik)

- `_covers` (`service.py:165`) `journal.may_correct`-dan `builder.covers`-a keçir; `queue` (`service.py:232`) academic_office-ə də eyni süzgəci tətbiq edir.
- VERBS `r_academy`-dan `domain.py`-a köçür (`test_layers.py`); `syllabus_gen` oradan idxal edir.
- Bildiriş alıcıları `timetable.service` keçidi ilə (`heads_of`, `timetable_office`); yeni keçid lazımdırsa bir sətirlik pass-through.
- Tutor siyasəti `syllabus.service`-dən oxunur, `legacy` onu çağırır.
- Şərh cədvəli INVENTORY və `data-inventory.md`-də (`author_id`, `resolved_by`, `text`); `test_privacy.py` yoxlayır.
- Hər yeni marşrut `matrix.json`-da; `/verify/syllabus/{code}` `auth=False`, `LIMITS["verify"]`, naməlum kod 404.
- Növbə sabit sayda sorğu: `graded` və `drafts_pending` bütün səhifə üçün bir sorğu; `queryplan.py`-yə yeni marşrutlar.
- Saat/qiymət yazısı yoxdur; `refresh_finals` və `has_grades` journal.service-dir.

## 6. Tikinti sırası

Batch 1 (S1, S5, S2, S3, S6, S7, S8, S9, S10) → Batch 2 (S4, S11, 0251/0252) ‖ Batch 3 (S13) → i18n bir dəfə → Batch 4 (S12) → i18n → tam test.
