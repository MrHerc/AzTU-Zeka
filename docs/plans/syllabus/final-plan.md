# Sillabus proqramı: yekun plan (2026-12-17)

Əsas: `docs/plans/syllabus-plan-2026-12-06.md` (33 düzəliş, S1–S13) və `docs/plans/syllabus/decisions.md` (C1–C16, axın).
Baza: `810d54e`, budaq `claude/tender-meitner-avsvvh-syllabus`. Bu sənəd hər tapşırığı kodla yenidən tutuşdurur.
Qərarlar dəyişmir. Fərq olan yerdə bu sənəd əsasdır, çünki kodu oxuyub.

## 0. Yenidən yoxlamanın nəticəsi

Giriş planının 33 düzəlişi kodla təsdiqləndi (aşağıdakı istisnalarla). Əlavə 17 tapıntı var. Hər biri bir tapşırığa düşür.

| # | Tapıntı (fayl:sətir) | Nəticə |
|---|---|---|
| K1 | `builder.covers` `department_id`, `faculty_id`, `course_id` oxuyur (`timetable/builder.py:170`). `repo.course` `SELECT * FROM courses`-dur: `faculty_id` və `course_id` yoxdur (`syllabus/repo.py:9`). | `_covers` üçün `repo.course_scope` lazımdır. Yoxsa fakültə qrantı heç nəyi örtməz. S5. |
| K2 | `may_read` `journal.READERS`-i hər fənnə buraxır (`journal/service.py:15,166`). Əhatədən kənar tədris şöbəsi `act`-da 403 alardı, kafedra müdiri isə 404 alır. | Qərar addımı və şərhdə əhatədən kənar hər iki rol 404 alır. Oxu dəyişmir. S5. |
| K3 | `heads_of`, `timetable_office` yalnız `timetable/repo.py:377,472`-dədir. `timetable/service.py`-də keçid yoxdur. «Fakültəni əhatə edən tədris şöbəsi» üçün köməkçi ümumiyyətlə yoxdur. | `timetable.service`-ə üç bir sətirlik keçid, `repo.academic_offices_of(faculty_id)` yeni. S2. |
| K4 | `tenant.load` yalnız bölmələri qaytarır (`core/tenant.py:55-59`). `rules.get("hours_per_credit")` (`syllabus_gen.py:248`) və `rules.get("ai_policy")` (`domain.py:363`) heç vaxt dəyər tapmır. | Yeni `syllabus` bölməsi: `hours_per_credit`, `min_outcomes`, `min_literature`. `tenant.problem` dispetçeri və `/admin` kartı da lazımdır, yoxsa universitet onu dəyişə bilməz. S3. |
| K5 | «DEMO» `docs.py`-da beş yerdədir: `:73`, `:75`, `:217`, `:238`, `:313`. Giriş planı yalnız `:73-76`-nı deyir. | S15 hamısını bir funksiyaya bağlayır. |
| K6 | Çap səhifəsinin `<head>`-ində `viewport` yoxdur (`r_academy.py:251`). `docs._page`-də var (`docs.py:52`). | Telefon düzülüşünün kökü budur. CSS təkbaşına düzəltməz. S11. |
| K7 | İşçinin sillabusu oxuduğu ekran yoxdur. `/teacher/syllabus` `/api/courses`-dən müəllimin fənlərini götürür (`syllabus.js:180`). İcmalın sətri heç yerə aça bilmir. Qaralamaya şərh yazmağa da yer yoxdur: növbə yalnız göndərilmişi göstərir. | Yeni ekran `/syllabi/course/:id`. S16. |
| K8 | «16-cı həftə»: `my_course` dərsləri `week_no` ilə qruplaşdırır (`builder.py:611`). Tədris həftəsi `(gün − teaching_start) // 7 + 1`-dir. Dərsə ayrıca sahə lazım deyil. | Qruplaşdırma dəyişir. `my_course` həm də `user["id"]`-nin vaxtlarını oxuyur (`:605`): işçi üçün baş müəllimin id-si verilməlidir. `course_access` işçini əhatəsiz buraxır (`common.py:345-357`). S9. |
| K9 | `validate` dörd yerdən çağırılır, cavabı `(clean, problem)`-dır. Formanı dəyişmək hamısını sındırır. | `validate_where` əlavə olunur, `validate` onu bükür. 400 cavabı `timetable/routes.py:20`-dəki kimi `json_resp({"error", "where"}, 400)` olur, `err.data` JS-də artıq var (`core.js:38`). S3. |
| K10 | `repo.set_status` şərtsizdir (`repo.py:155`). İki paralel addım bir-birinin üstünə yazır. | `WHERE id=? AND status=?`, sətir dəyişməyibsə 409. S1. |
| K11 | `revising` vəziyyəti JS-də `OV_STATE()[x.state][1]`-i sındırır (`syllabus.js:549`). Düzəliş 5 ilə eyni növ xətadır. | Batch 1 `OV_STATE`-ə bir sətir əlavə edir. S9. |
| K12 | Seed `syllabus_versions`-ə yazmır. Mövcud bazalarda dərc olunmuş versiyaların kodu olmayacaq. | 0251 onlara `upper(hex(randomblob(6)))` yazır. S11. |
| K13 | Marşrut nümunəsi `[^/]+`-dır (`core/web.py:247`). `/verify/{code}` `/verify/syllabus/X`-i tutmur. | Toqquşma yoxdur. S11. |
| K14 | Düzəliş 8 imtahan testlərinin sillabus dərc etdiyini deyir. `api/syllabi` yalnız bu fayllardadır: `test_a11y`, `test_flow_teacher`, `test_frameworks`, `test_security`, `test_security_review`, `test_syllabus*` (6 fayl), `tests/load/test_query_plans`, `tests/unit/test_queryplan_steps`. | Bloklar yalnız bunlara toxunur. `test_a11y.py:42-66` mütləq sınır: N2 tədris olunmur, komponentlərin nəticəsi boşdur. S3. |
| K15 | C5 üçün `copy_from`-un nüvəsi müəllimin sorğusuna bağlıdır (`service.py:310-339`). `sources` «mənim fənlərim»i də verir (`:290-296`). | Nüvə `_copy`-a çıxır. Batch yalnız eyni kodun əvvəlki semestrini götürür. S10. |
| K16 | Qayda göndərmə ilə təsdiq arasında dəyişə bilər. Kafedra dərc oluna bilməyən versiyanı təsdiqləyər. | Eyni qapı (`_gate`) göndərmə, təsdiq və dərcdə işləyir. S3. |
| K17 | `repo.has_grades` `grades` cədvəlini birbaşa oxuyur (`repo.py:168`). Bütövlük proqramı balı `grade_events`-ə köçürür. | `journal.service.has_scores` keçidi. S3. |

Giriş planından düşən: «dərsə `teaching_week` sahəsi» (K8 daha sadədir). Qalan hər şey qalır.

## 1. Hədəf axın, ekran-ekran

Vəziyyətlər: `draft → submitted → approved → published`; `returned` müəllifə qayıdır; yeni göndərmə əvvəlki `submitted/approved`-u `withdrawn` edir. Aktorlar və əhatə: `decisions.md` §2.

**E1. Redaktor `/teacher/syllabus?course=` (baş müəllim; unit müəllimi oxuyur).**
- Üstdə vəziyyət zolağı: versiya, status, son addım. Qaytarılıbsa, son qaytarılmış versiyanın qeydi.
- Bölmələr: məqsəd (`aim`), təsvir, nəticələr, həftəlik plan, qiymətləndirmə, qaydalar, prerekvizitlər, ədəbiyyat, iş yükü.
- Yoxlama siyahısı (`#syl-checks`): bloklar qırmızı, xəbərdarlıqlar sarı. Hər sətir öz sahəsinə aparır.
- Şərh paneli: açıq şərhlər bölmə üzrə. «Həll olundu» düyməsi yalnız baş müəllimdədir.
- «Cədvəlim»: təsdiqlənmiş vaxtlar; hər plan həftəsinin dərs tarixləri tədris həftəsi ilə.
- Düymələr: «Saxla», «Təsdiqə göndər» (blok varsa bağlı, səbəbi yazılır), «Layihə hazırla» (boşda) / «Layihəni yenidən hazırla», «Başqa sillabusdan köçür», «Çap».
- Saxlama xətası: sahə vurğulanır, fokus ona keçir.

**E2. Oxu ekranı `/syllabi/course/:id[?v=]` (kafedra müdiri, dekanlıq, tədris şöbəsi, rəhbərlik).**
- Yalnız oxu: mətn, etiketlər, yoxlama siyahısı, addımların tarixçəsi, versiyalar, «Cədvəlim» (baş müəllimin).
- Əhatəsindəki kafedra müdiri, dekanlıq və tədris şöbəsi bölməyə şərh yazır. Rəhbərlik yazmır.
- Öz addımı olan rol üçün «Qərar ver» düyməsi E3 pəncərəsini açır.

**E3. Növbə `/syllabi` (kafedra müdiri: göndərilmişlər; tədris şöbəsi: təsdiqlənmişlər; hər biri öz əhatəsində).**
- Sətir: fənn, müəllif, versiya, gözləmə günü, Forma №3 fərqi, dəyişiklik sayı.
- Pəncərə: mətn, yoxlama siyahısı, açıq şərhlər, fərq (köhnə və yeni dəyər yan-yana).
- Kafedra: «Təsdiqlə» (ayrıca təsdiq sualı, könüllü protokol № və tarixi) və «Geri qaytar» (qeyd ≥ 3 simvol).
- Tədris şöbəsi: «Dərc et»; bal varsa, icazə qutusu və səbəb ilk ekranda; «Geri qaytar».

**E4. İcmal `/syllabi/overview` (rəhbərlik, tədris şöbəsi, dekanlıq, kafedra müdiri: öz əhatəsi).**
- Vəziyyətlər: yoxdur, qaralama, təqdim olunub, kafedra təsdiqləyib, dərc olunub, «dərc olunub, yeni versiya hazırlanır».
- Sətir E2-ni açır. Sütun: gözləmə günü. Nişan: müəllimin vaxtları təsdiqlənməyib (C14, bloklamır).
- «Layihələri hazırla»: yalnız tədris şöbəsi və kafedra müdiri. Yanında «hazırlanır: N».

**E5. Çap `/syllabus/{cid}[?v=]` (tələbə yalnız dərc olunmuşu; işçilər və `office`).**
- Başlıq: universitet (düzgün böyük hərflə), fakültə, kafedra, semestr, ixtisas, kod, kredit, müəllim.
- Məzmun müəllifin dilində, etiketlər Azərbaycan dilində (C8).
- Təsdiq bloku: hazırlayan, kafedra müdiri (protokol № və tarixi varsa), dərc edən; adlar və tarixlər `syllabus_steps`-dən.
- Dərc olunmuşda: QR, doğrulama kodu, məzmunun SHA-256-sının ilk 16 simvolu. Qaralamada QR yoxdur, «qaralama» yazılır.
- Damğa: demo «DEMO», prod «Elektron imza ilə təsdiqlənməyib» (C16).
- 390 px-də üfüqi sürüşmə yoxdur. Çap A4-dür.

**E6. Doğrulama `/verify/syllabus/{code}` (girişsiz).**
- Göstərir: kod, fənnin kodu və adı, semestr, versiya, dərc tarixi, SHA-256-nın ilk 16 simvolu, «qüvvədədir» və ya «əvəzlənib».
- Mətn, müəllim adı və şəxsi məlumat yoxdur. Naməlum kod 404. Dəqiqədə 60 sorğudan sonra 429.

**E7. Tələbənin fənn səhifəsi.** Yalnız dərc olunmuş versiya; çapa keçid. Əvəzləyən dərcdə qeyd yazılıbsa, bildiriş alır (C6).

**E8. Tutor ayarları (müəllimin fənn səhifəsi).** Dərc olunmuş AI siyasətinin icazə vermədiyi rejim bağlı görünür, səbəbi yazılır.

**E9. `/admin` ayarları, «Sillabus» kartı.** Bir kreditin saatı, minimum nəticə sayı, minimum ədəbiyyat sayı.

**E10. `/frameworks/coverage`.** Fənn sayı və «nəticələri görünən fənn» sayı ayrıca (SEC-FW-2 dəyişmir).

## 2. Tikinti tapşırıqları

Prioritet: **P0** bütövlük və icazə, **P1** axın və düzgünlük, **P2** keyfiyyət. Hər tapşırıq öz testi ilə bitir.
Mövcud Azərbaycan mətni yalnız `python tools/i18n.py rename MAP.json --apply` ilə dəyişir.
Yeni mətnin tərcüməsi `i18n/en/syllabus-flow.json` və `i18n/ru/syllabus-flow.json`-a yazılır.

### Batch 1. Backend axını (miqrasiyasız)

Fayllar: `modules/syllabus/{domain,service,repo,routes,frameworks}.py`, `modules/timetable/{service,repo,builder,routes,domain}.py` (yalnız keçidlər və `mine`), `modules/journal/service.py` (bir keçid), `core/tenant.py`, `legacy/r_learning.py` (yalnız tutor marşrutu), `legacy/syllabus_gen.py` (yalnız VERBS idxalı və `hours_per_credit`), `legacy/r_academy.py` (yalnız `STATUS_AZ`), `frontend/js/admin-settings.js` (bir kart), `frontend/js/syllabus.js` (yalnız `OV_STATE`-ə bir sətir), `tests/security/matrix.json`, `tests/sylhelp.py` (yeni), testlər.

**S1 (P0, M). Qərar yalnız cari versiyaya.**
- `approve`, `publish`, `return` yalnız o versiyada işləyir ki, ondan sonra `submitted/approved/published` versiya yoxdur. Əks halda 409 «Bu sillabusun yeni versiyası var».
- `submit` əvvəlki `submitted/approved` versiyaları `withdrawn` edir və hər birinə `syllabus_steps`-də `withdraw` addımı yazır.
- `withdrawn` versiyada hər addım 409 qaytarır, 403 yox. `_actions` onun üçün boş siyahı verir.
- `repo.set_status` şərtlidir (`AND status=?`). Sətir dəyişməyibsə 409 (K10).
- Oxucular yenilənir: `STATUS_AZ` (`r_academy.py:186`), `repo.pending` (dəyişmir, `withdrawn` onsuz da düşmür: test təsdiqləyir), `repo.decided` (dəyişmir).
- Qəbul (`tests/integration/test_syllabus_workflow.py`):
  - v3 göndərilib, v4 qaralama saxlanıb → v3 təsdiqlənir (200).
  - v3 göndərilib, v4 göndərilir → v3 `withdrawn`; v3-ə `approve` 409; v3 kafedranın növbəsində yoxdur; `syllabus_steps`-də `withdraw` sətri var.
  - v3 təsdiqlənib, v4 göndərilir → v3-ə `publish` 409; v3 tədris şöbəsinin növbəsində yoxdur.
  - Statusu artıq dəyişmiş versiyaya ikinci `approve` 409 qaytarır.
  - `answered_return` `withdrawn`-u qaytarılmış saymır (vahid test).

**S5 (P0, M). Vahid əhatə qaydası və rollar.**
- `repo.course_scope(c, cid)` → `{course_id, department_id, faculty_id, teacher_id}` (bir JOIN).
- `_covers(c, user, co)` = `builder.covers(builder.scope_of(c, user), course_scope)`. `dept_head` və `academic_office` üçün eynidir: `act`, `actions`, `queue`.
- Əhatədən kənar `dept_head` və `academic_office` qərar addımında 404 alır (K2). Oxu (`GET /api/syllabi/{id}`) dəyişmir.
- `queue`: `academic_office` üçün də əhatə süzgəci. Admin oxuyur, addımı yoxdur (dəyişmir).
- `OVERVIEW_ROLES`-a `dept_head`. `DRAFT_ROLES` dəyişmir (C11).
- `POST /api/syllabi/{id}/draft`: fənni oxuyan, amma baş müəllim olmayan müəllim 403 alır (indi 404).
- Qəbul (`test_syllabus_workflow.py`, `tests/security`):
  - Fakültə ilə məhdud `academic_office` qrantı başqa fakültənin `approved` versiyasını növbədə görmür, `publish` və `return` 404 qaytarır; öz fakültəsində 200.
  - Demo qrantlarının hər biri üçün `journal.repo.dept_head_covers` və yeni `_covers` hər demo fənnində eyni cavabı verir (parametrli test).
  - `dept_head` `/api/syllabi/overview`-da yalnız öz əhatəsinin fənlərini görür və `POST /api/syllabi/drafts` 200 qaytarır.
  - Unit müəllimi `POST /draft`-da 403 alır.
  - `python tests/security/test_authz_matrix.py` fərqi yalnız bu dəyişiklikləri göstərir.

**S3 (P1, L). Yoxlama siyahısı, qaydalar, qapı.**
- `tenant.DEFAULTS["syllabus"] = {"hours_per_credit": 30, "min_outcomes": 1, "min_literature": 0}`; `tenant._syllabus` yoxlayır (1–60, 1–20, 0–50); `problem()` dispetçerinə əlavə. `/admin` ayarlarında «Sillabus» kartı (E9). `syllabus_gen.py:248` oradan oxuyur.
- VERBS `modules/syllabus/domain.py`-a köçür; `syllabus_gen` və `r_academy` oradan idxal edir (`test_layers.py`). Yanında `UNMEASURABLE` siyahısı (bilir, başa düşür, anlayır, öyrənir, tanış olur, mənimsəyir, təsəvvür əldə edir).
- `domain.validate_where(data, rules) -> (clean, problem, where)`; `validate` onu bükür (K9). `where` nümunələri: `outcomes.2.text`, `plan.3.topic`, `assessment.1.weight`, `rules.attendance_limit`, `literature.0.title`, `workload.lab`.
- `validate` nəticə sayını `rules["syllabus"]["min_outcomes"]`-dan, ədəbiyyatı `min_literature`-dan yoxlayır (0-da yoxlamır). Mövcud 400 mətnləri dəyişmir.
- `domain.checks(data, tags, credits=None, rules=None, imported=None)`: köhnə açarlar (`untaught`, `unassessed`, `bloom`, `notes`) qalır, `items: [{id, level, where, text}]` və `blocked: bool` əlavə olunur. Səviyyələr bir cədvəldədir (`CHECK_LEVELS`).

| id | Səviyyə | Şərt |
|---|---|---|
| `untaught` | block | nəticə heç bir həftədə yoxdur |
| `unassessed` | block | nəticə heç bir komponentdə yoxdur |
| `placeholder` | block | həftənin mövzusu `NO_TOPIC`-dur (köhnə və yeni mətn, `PLACEHOLDERS` dəsti) |
| `rule` | block | `validate` bu günkü `tenant.load` ilə rədd edir (yalnız qapıda) |
| `hours_credit` | warn | saatların cəmi ≠ kredit × `hours_per_credit` |
| `weeks_cover` | warn | plan 1…`timetable.weeks_expected` həftələrini örtmür və ya ondan artıq həftə var |
| `verb_unmeasurable` | warn | nəticədə `UNMEASURABLE` feli var |
| `verb_double` | warn | nəticədə iki fərqli Bloom feli var (söz sərhədi ilə, hərf böyüklüyünə baxmadan) |
| `verb_level` | warn | nəticənin feli başqa Bloom səviyyəsinindir |
| `bloom_tag` | warn | Bloom bəndi səviyyədən fərqlidir (mövcud `bloom`) |
| `no_main_book` | warn | əsas dərslik yoxdur (mövcud qeyd) |
| `forma3` | warn | saatlar Forma №3-dən fərqlidir (`workload_diff`) |
| digər mövcud `notes` | warn | dəyişmir |

- `service._gate(c, co, v)`: `validate` + `checks` bu günkü qaydalarla. `submit`, `approve` və `publish` blokda 409 qaytarır, cavabda `items` var (K16). `state()` və `version()` `checks`-ə kredit, qaydalar və Forma №3-ü verir; `checks.items[].text` marşrutda `localize` olunur.
- Saxlamanın 400 cavabı: `{"error": …, "where": …}`.
- `repo.has_grades` silinir; `journal.service.has_scores(c, cid)` keçidi işlədilir (K17). `refresh_finals` onsuz da oradadır.
- `tests/sylhelp.py`: `aligned(d)` hər nəticəni bir həftəyə və bir komponentə bağlayır, yer tutucu mövzunu əvəz edir. K14-dəki fayllar göndərmədən əvvəl onu çağırır.
- Qəbul:
  - `tests/unit/test_syllabus_validation.py`: cədvəlin hər sətri üçün bir müsbət, bir mənfi hal; `where` hər `validate` rəddində gözlənilən sahədir.
  - Yer tutuculu və ya nəticəsi tədris olunmayan versiyaya `submit` 409 qaytarır, cavabda `items` var.
  - Təsdiqdən sonra `tenant` imtahan çəkisi dəyişir → `publish` 409 qaytarır, id `rule`.
  - `min_outcomes=3` olanda 2 nəticəli saxlama 400; `min_literature=1` olanda ədəbiyyatsız saxlama 400; defoltda hər ikisi 200.
  - Köhnə açarlar cavabda qalır (`untaught`, `unassessed`, `bloom`).
  - Tam dəst yaşıldır (K14 faylları daxil).

**S2 (P1, S). Bildirişlər.**
- `timetable.service`-ə keçidlər: `heads_of`, `timetable_office`, `academic_offices_of(c, faculty_id)` (universitet əhatəli ∪ həmin fakültənin qrantı).
- `submit` → `heads_of(department, faculty)`, keçid `/syllabi`.
- `approve` → `academic_offices_of(faculty)`; müəllifə də «kafedra təsdiqlədi».
- `return` → müəllif, qeydlə.
- `publish` → müəllif, baş müəllim, aktiv unit müəllimləri. Əvvəl dərc olunmuş versiya varsa və qeyd yazılıbsa, kursa yazılmış tələbələr də (C6). Bildirişin mətnində qeyd və icazə səbəbi yoxdur.
- Qəbul (`test_syllabus_workflow.py`): hər addımdan sonra `notifications`-da gözlənilən alıcılar var, başqası yoxdur; ilk dərcdə tələbə sətri yoxdur; əvəzləyən dərcdə qeyd varsa var, yoxdursa yoxdur; `publish` bildirişində icazə səbəbinin mətni tapılmır; fakültə qrantlı tədris şöbəsi başqa fakültənin təsdiqindən xəbər almır.

**S6 (P1, S). Dərcdən sonra tutor siyasəti.**
- `syllabus.service.tutor_policy(c, cid) -> (modes, locked) | None` (dərc olunmuş versiyadan).
- `PUT /api/courses/{id}/tutor`: siyasətdən kənar rejim və ya `forbidden`-də kilidin açılması 400. Fənnin cavabına `tutor_allowed` əlavə olunur (E8 üçün).
- Qəbul (`test_syllabus_workflow.py`): `limited` dərcdən sonra `explain` 400; `forbidden`-də `locked=false` 400; dərc olunmamış fəndə davranış dəyişmir.
- Qeyd: `r_learning.py`-da yalnız bu marşruta toxunulur (bütövlük proqramı eyni faylı dəyişir).

**S7 (P1, S). Etiketlər yalnız baş müəllimin.**
- `frameworks.set_outcome` və `can_map` `service.may_write` tələb edir (`frameworks.py:270,277`).
- Qəbul (`test_frameworks.py`): unit müəllimi `PUT …/outcomes/N1/items`-də 403 alır və `can_map=false` görür; baş müəllim üçün dəyişmir; göndərilmiş versiya donmuş etiketlərini göstərir.

**S8 (P2, S). Məqsəd sahəsi.**
- `aim` (≤ 1000 simvol, könüllü) `validate`, `diff` sırası, `copied` və `initial`-da (boş).
- Qəbul: `aim`-siz köhnə versiya oxunur və fərqdə xəta vermir; `aim` dəyişəndə `diff` `aim` bölməsini göstərir; 1001 simvol 400, `where="aim"`.

**S9 (P1, M). Cədvəlim, icmal, əhatə hesabatı, növbə.**
- `timetable.domain.teaching_week(day, start) = (day − start).days // 7 + 1`. `my_course` onunla qruplaşdırır (K8). `week_no` dəyişmir.
- `my_course(c, teacher_id, course)`: müəllim üçün özü, işçi üçün `course["teacher_id"]`.
- `GET /api/timetable/courses/{id}/mine` rolları: `teacher`, `dept_head`, `office`, `academic_office`. İşçi əhatədən kənarda 404 alır (`builder.covers`).
- `overview_state(latest_status, published)`: dərc olunmuş versiya var və son versiya `draft/returned`-dirsə `revising`. `OVERVIEW`, `STATE_LABEL`, CSV və JS-in `OV_STATE` xəritəsi (K11).
- İcmalın sətri: `waiting_days` (son `submitted/approved` addımından), `availability_approved` (baş müəllimin vaxtları, bütün səhifə üçün bir sorğu). Cavab: `drafts_pending` (növbədə neçə fənn var, əhatə daxilində).
- Növbə elementi: `graded` (bütün səhifə üçün bir sorğu, `journal.service` ilə), `waiting_days`.
- `/api/frameworks/coverage`: `readable_courses` (nəticələri bu istifadəçiyə görünən fənlər). `courses` dəyişmir.
- Qəbul:
  - `test_syllabus_timetable.py`: çərşənbə axşamı başlayan 15 həftəlik semestrdə `weeks` 1…15-dir, 16 yoxdur; əhatəsindəki kafedra müdiri baş müəllimin vaxtlarını oxuyur; əhatədən kənar 404.
  - `test_syllabus_review.py`: dərc olunmuş + yeni qaralama → `revising`, sayğac və CSV-də var; `waiting_days` saxta saatla 3 gün sonra 3-dür.
  - `tests/load/test_query_plans.py`: növbə və icmal səhifəsi əvvəlki sorğu sayından ən çox 2 artıq sorğu işlədir, tam skan yoxdur.
  - `test_frameworks.py`: oxuya bilmədiyi qaralamalı fənn `courses`-da sayılır, `readable_courses`-da yox.

**S10 (P1, M). Batch layihələri: mənbə və kilid.**
- `copy_from`-un nüvəsi `_copy(c, teacher, co, source)` olur (K15).
- `drafts_work`: əvvəl eyni kodun əvvəlki semestrdəki ən son dərc olunmuş versiyası axtarılır (C5); varsa `_copy`, `source = {"kind": "copy", …}`; yoxdursa generator.
- Hesablama (`draft` / `copied` + `validate`) tranzaksiyadan kənardadır. Sonra `BEGIN IMMEDIATE`, `draftless` yenidən yoxlanır, saxlanır.
- Bildiriş mətni: köçürülübsə «əvvəlki semestrin dərc olunmuş sillabusundan köçürüldü», generatordursa «köməkçi nəticələr, plan və qiymətləndirmə ilə ilk layihəni hazırladı» (`rename` ilə). Mənbə yoxdursa «məzmun lazımdır» (dəyişmir).
- Qəbul (`test_syllabus_drafts.py`): əvəzlənmiş `build_syllabus` çağırılanda `c.in_transaction` false-dur; eyni fənn iki dəfə növbəyə düşəndə bir versiya yaranır; əvvəlki semestrdə dərc olunmuş sillabusu olan fənnin layihəsi onun nəticələrini daşıyır və `source.kind == "copy"`-dur, saatlar bu fənnin Forma №3-ündəndir; köçürülmüş layihə də `checks`-dən keçir (blok varsa siyahıda görünür, saxlanır).

### Batch 2. Şərhlər, protokol, çap, doğrulama (Batch 1-dən sonra)

Fayllar: `backend/migrations/0251_syllabus_notes.sql`, `0252_syllabus_protocol.sql`, `modules/syllabus/{repo,service,routes}.py` (yeni funksiyalar), `modules/identity/repo.py` (INVENTORY), `docs/privacy/data-inventory.md`, `legacy/r_academy.py`, `legacy/docs.py`, `legacy/r_services.py` (yalnız `render_verify` çağırışı dəyişərsə), `frontend/css/doc.css`, `tests/security/matrix.json`, `tools/queryplan.py`, testlər.

**Miqrasiyalar.**
- `0251`: `syllabus_notes(id, course_id, version_id, section, item, author_id, text, created_at, resolved_by, resolved_at)`, indeks `(course_id, resolved_at)`; `syllabus_versions.verify_code TEXT`; qismən unikal indeks (`WHERE verify_code IS NOT NULL`); mövcud `published` sətirlərinə `upper(hex(randomblob(6)))` (K12).
- `0252`: `syllabus_versions.protocol_no TEXT`, `protocol_date TEXT`.
- Qəbul: `python backend/manage.py migrate` təmiz və mövcud bazada keçir; `status` checksum fərqi göstərmir; `tests/migration` yaşıldır.

**S4 (P1, M). Bölmə şərhləri.**
- `GET /api/syllabi/{id}/notes` (fənni oxuyan hər işçi), `POST /api/syllabi/{id}/notes` (`dept_head`, `office`, `academic_office`), `POST /api/syllabi/{id}/notes/{nid:int}/resolve` (`teacher`).
- Yazan: əhatəsindəki üç rol; əhatədən kənar 404. Həll edən: yalnız baş müəllim; unit müəllimi 403.
- Gövdə: `version` (fənnin `withdrawn` olmayan versiyası), `section` (sillabusun bölmələrindən biri), `item` (≤ 100, könüllü: N2, həftə 3), `text` (2–1000). Fənn üzrə 200 açıq şərhdən sonra 409.
- Siyahı fənn üzrədir: açıq şərhlər əvvəl, hər birində versiya nömrəsi, müəllifin adı və rolu. Mətn `Lit`-dir, tərcümə olunmur.
- Yeni şərh → baş müəllimə bildiriş (mətnsiz, bölmənin adı ilə). Hər şərh və hər həll audit sətridir.
- `checks.items`-ə `open_notes` (warn, say ilə) xidmət səviyyəsində əlavə olunur. Bloklamır.
- INVENTORY və `data-inventory.md`: `syllabus_notes.author_id`, `resolved_by`, `text` (addımlarla eyni qayda).
- Qəbul (`tests/integration/test_syllabus_notes.py`): əhatə (üç rol içəridə 200, kənarda 404; rəhbərlik və admin 403); unit müəllimi oxuyur, həll edə bilmir; həll olunmuş şərh açıq siyahıdan düşür; bildiriş və iki audit sətri; 1 və 1001 simvol 400; `test_privacy.py` və `test_authz_matrix.py` yaşıl; `tools/queryplan.py`-də şərh siyahısı tam skansızdır.

**S14 (P2, S). Kafedra iclasının protokolu (C9).**
- `approve` gövdəsi: könüllü `protocol_no` (≤ 40), `protocol_date` (ISO, bu gündən gec deyil). Yanlış tarix 400. Versiyada saxlanır.
- Qəbul (`test_syllabus_workflow.py`): protokollu təsdiq saxlanır və çapın təsdiq blokunda görünür; protokolsuz təsdiq əvvəlki kimi işləyir; gələcək tarix 400.

**S11 (P1, L). Çap və doğrulama.**
- Dərcdə `verify_code` yaranır (12 simvol, `secrets`, toqquşmada təkrar). `GET /api/syllabi/{id}` dərc olunmuş versiyada kodu verir.
- `GET /verify/syllabus/{code}`: `auth=False`, `LIMITS["verify"]`, E6-nın sahələri. «Əvəzlənib»: eyni fənnin daha yeni `published` versiyası var.
- Çap (`/syllabus/{cid}`): rollara `office`; `<meta name="viewport">` (K6); başlıqda fakültə, kafedra, semestr, ixtisas (bazada varsa; yoxdursa sətir yazılmır); «Kredit (AKTS)» → «Kredit»; tarixlər `docs.dmy`; `aim` sətri; imtahan minimumu (`grading.exam.min` > 0 olanda); düymədə emoji yoxdur.
- Təsdiq bloku `repo.steps`-dən: hazırlayan (submit), kafedra müdiri (approve, protokol), dərc edən (publish). Qaralamada blok yoxdur.
- QR yalnız dərc olunmuşda; ünvan `ctx(c)["base_url"]` ilə mütləqdir. Altında kod və SHA-256-nın ilk 16 simvolu (`syllabus_versions.data`-dan hesablanır, sütun yoxdur).
- `doc.css`: `.paper.syllabus` üçün `@media screen and (max-width: 820px)` (en 100%, kiçik kənar, cədvəllər sarınır). `.paper`-in ümumi qaydası və `@media print` dəyişmir.
- Qəbul (`test_syllabus_pages.py`, `test_syllabus_review.py`):
  - Dərc olunmuş çapda `<svg` və kod var, qaralamada yoxdur.
  - Doğrulama: düzgün kod 200 və fənnin kodu var, nəticə mətni və müəllim adı yoxdur; naməlum kod 404; 61-ci sorğu 429; yeni versiya dərc olunandan sonra köhnə kod «əvəzlənib» göstərir.
  - `office` çapı açır (200); tələbə qaralamanı aça bilmir (404).
  - Brauzer (`tests/e2e`): 390 px-də `document.documentElement.scrollWidth ≤ 390`.
  - Təsdiq blokunda üç ad və tarixlər `dd.mm.yyyy` formatındadır.

**S15 (P1, S). Damğa və böyük hərf (bütün rəsmi sənədlər).**
- `docs.az_upper(s)` (`i→İ`, `ı→I`, sonra `upper`): `docs.py:59` və `r_academy.py:236`.
- `docs.stamp(en=False)`: demo «DEMO — hüquqi qüvvəsi yoxdur», prod «Elektron imza ilə təsdiqlənməyib» (en: «Not confirmed by an electronic signature»). Beş yer (K5) və sillabusun altlığı ondan oxuyur. Prod-da böyük «DEMO» su nişanı yoxdur; «Pilotda ASAN İmza…» cümləsi və «DEMO versiya» yalnız demodadır.
- Qəbul (`test_syllabus_pages.py` və sənəd testləri): arayışın başlığında «TEXNİKİ» var, «TEXNIKI» yoxdur; `ZEKA_MODE=prod`-da arayış, transkript, doğrulama və sillabus səhifələrində «DEMO» sözü yoxdur, yeni mətn var; demoda mövcud testlər dəyişmədən keçir.

### Batch 3. Generator (Batch 1-dən sonra, Batch 2 ilə paralel)

Fayllar: `legacy/syllabus_gen.py`, `modules/syllabus/domain.py` (yalnız `initial`, `_links`, `NO_TOPIC`), `tests/integration/test_syllabus_assistant.py`.

**S13 (P1, M). Generatorun mətni və plan.**
- Düstur çərçivələri silinir (`syllabus_gen.py:43-60`). Nəticə mühazirənin başlığından qurulur; düstur yalnız mötərizədə qala bilər.
- Qlossari sözlərindən («… terminlərini …») nəticə qurulmur.
- N6 (lab hesabatı) «Laboratoriya işi» olan həftələrə bağlanır, son mühazirənin həftələrinə yox (`domain.py:256`).
- Həftə mövzusu mühazirə başlığını təkrarlamır (`:306`). Fəaliyyət həftənin öz saatlarından qurulur.
- Təsvirə kredit cümləsi yapışdırılmır (`:332`).
- Kollokvium həftənin fəaliyyətidir: həftə öz mövzusunu saxlayır, 15 tədris həftəsinin hamısı mövzu alır (C13). Son həftə yekun təkrardır (dəyişmir). `_links` kollokvium həftəsini də tədris həftəsi sayır.
- Fənnin mənbəli `references` siyahısı varsa «əlavə» ədəbiyyat kimi təklif olunur; yoxdursa siyahı boş qalır.
- `NO_TOPIC`-un mətni dəyişərsə, köhnə mətn `PLACEHOLDERS`-də qalır (S3).
- Qəbul (golden: ELM-2105, KOMP-1102, İNG-1105):
  - Heç bir nəticədə «düsturunu», «düsturundan», «terminlərini», «terminlərinin» yoxdur.
  - Hər nəticədə VERBS-dən düz bir fel var (`verb_double` və `verb_unmeasurable` boşdur).
  - N6-nın həftələri lab həftələrinin alt çoxluğudur.
  - Kollokvium həftəsinin mövzusu komponentin adı deyil, fəaliyyətində kollokvium var.
  - Tədris həftələrinin fəaliyyətləri hamısı eyni deyil; heç bir mövzu «Mühazirə N» prefiksi ilə başlamır.
  - Mənbəsiz həftədə yer tutucu qalır; materialsız və təsvirsiz fəndə (ELM-2206) nəticə uydurulmur.
  - ELM-2105-in layihəsi `aligned` olmadan `checks.blocked == false` verir.
  - «Kirxhof» böyük hərfini saxlayır (2784cbb-nin testi keçir).

### Batch 4. Frontend (Batch 2 və 3-dən sonra)

Fayllar: `frontend/js/syllabus.js`, `frontend/js/shell.js`, `frontend/js/teacher.js` (tutor ayarları), `frontend/css/m-*.css`, `tests/integration/test_a11y.py`, `tests/e2e/a11y.js`, `tests/e2e/syllabus.js`, `tests/integration/test_syllabus_pages.py`.

**S12 (P1, L). Redaktor (E1).**
- Yoxlama siyahısı `checks.items`-dən qurulur; sətrə klik sahəyə fokus verir. Redaktə zamanı siyahı JS-in öz hesabı ilə yenilənir, saxlamadan sonra serverinki ilə əvəz olunur.
- Blok varsa «Təsdiqə göndər» bağlıdır və səbəbi yazılır. «Bu, xəbərdarlıqdır…» mətni yalnız blok olmayanda görünür (`rename`).
- 400 cavabında `err.data.where` sahəsi `aria-invalid` alır, fokus ona keçir, xəta sahənin yanında yazılır.
- Boş vəziyyət: material yoxdursa bunu deyir və boş N1 sətri verir. İkinci düymə «Layihəni yenidən hazırla» olur (`rename`).
- «Saxladıqdan sonra» → «Çərçivə bəndləri saxlanandan sonra seçilir» (`rename`).
- Məqsəd sahəsi (S8). Şərh paneli (S4): bölmə başlığında açıq şərh sayı, «Həll olundu».
- Qaytarma banneri son qaytarılmış versiyanın qeydini göstərir.
- «Bundan davam et» itəcək etiketləri əvvəlcədən sadalayır.
- Cədvəlim: `mine.weeks` tədris həftəsidir; hər dərsdə həftə günü; «əlavə həftə» xəbərdarlığı yalnız plan `weeks_expected`-dən qısadırsa; izah `published` bayrağına görə.
- Telefonda səhifə məsləhəti yazı sahəsini örtmür.
- Saxlama vaxtı əvvəl ölçülür (PUT-un server vaxtı, demo ELM-2105). 1 saniyədən çoxdursa səbəbi tapılıb düzəldilir; nəticə `docs/perf/`-ə bir sətirlə yazılır.
- Qəbul (`tests/e2e/syllabus.js`, `test_syllabus_pages.py`): bloklu qaralamada göndərmə düyməsi `disabled`-dir; siyahı sətrinə klikdən sonra `document.activeElement` həmin sahədir; yanlış çəki ilə saxlamada sahə `aria-invalid="true"` alır; şərh həll olunandan sonra sayğac azalır; Cədvəlimdə «Həftə 16» mətni yoxdur; konsolda xəta yoxdur.

**S16 (P1, M). Oxu ekranı, növbə, icmal, tutor (E2, E3, E4, E8).**
- `/syllabi/course/:id`: E2. `/teacher/syllabus` müəllim olmayanı ora (fənn yoxdursa `/syllabi`-yə) yönləndirir.
- Növbə pəncərəsi: təsdiq sualı; protokol sahələri; `diffList` köhnə və yeni dəyəri göstərir; «İlk dərc» yalnız dərc olunmuş versiya olmayanda; `graded` olanda icazə qutusu ilk ekranda; açıq şərhlər; yoxlama siyahısı; 409-da (`items`) siyahı göstərilir.
- İcmal: `dept_head` üçün nav bəndi (`shell.js`); sətir E2-yə keçid; `revising`; gözləmə günü; vaxt nişanı; «hazırlanır: N»; `table-wrap`-a `tabindex="0"`, `role="region"`, ad.
- Tutor ayarları: `tutor_allowed`-dan kənar rejim `disabled`, yanında «Sillabusun AI siyasəti icazə vermir».
- Əhatə hesabatı: iki say ayrıca.
- `SCREENS`-ə (`test_a11y.py` və `a11y.js`): `syllabus-overview` (dept_head), `syllabus-read` (office, şərh paneli açıq), `syllabus-verify` (girişsiz). 1280 və 390 px, açıq və tünd: heç bir pozuntu.
- Qəbul: yuxarıdakı a11y; `tests/e2e/syllabus.js`-də icmal sətrindən E2 açılır, dekanlıq şərh yazır, müəllim onu görür; `for f in frontend/js/*.js; do node --check "$f"; done`.

### Batch 5. Tərcümə, tam yoxlama, sənədlər (hamısından sonra)

**S17 (P1, M).**
- `python tools/i18n.py extract`; yeni açarlar `i18n/en|ru/syllabus-flow.json`-da tərcümə olunur (`i18n/BRIEF.md`, `STYLE.md`); `build`; `stats` 100%; `lint` yeni tapıntı vermir. Yaradılan kataloqlar (`frontend/locales`, `core/locales`) proqram budağına commit olunmur: birləşmədə yenidən qurulur.
- `tools/queryplan.py` və `tests/load/test_query_plans.py`: növbə (fakültə qrantlı tədris şöbəsi ilə), icmal (`dept_head` ilə), şərh siyahısı, doğrulama, `mine` (işçi ilə).
- Tam dəst: `python -m pytest -q`; `ruff check . && mypy`; `python tools/queryplan.py --dataset university`.
- Brauzer gəzintisi (aşağıda §3) üç dildə, 1440 və 390 px-də; tapılan hər qüsur düzəldilir və ya burada adı ilə qalır.
- Sənədlər: `CLAUDE.md`-də «Syllabus» bəndi (yeni status, qapı, şərhlər, doğrulama, `tenant.syllabus`), `docs/CODEMAP.md`, `docs/DEMO.md`-də sillabus ssenarisi, `tests/security/matrix.json`-un son fərqi.
- Qəbul: yuxarıdakı əmrlərin hamısı sıfır xəta ilə bitir; gəzintinin nəticəsi `docs/review/syllabus-walk-2026-12.md`-dədir.

**Ardıcıllıq:** Batch 1 → (Batch 2 ‖ Batch 3) → Batch 4 → Batch 5. Hər batch-dan sonra tam dəst yaşıl, commit və push yalnız `claude/tender-meitner-avsvvh-syllabus`-a.

**Etməyəcəyimiz (adı ilə):**
- Kafedra müdirinin birgə redaktəsi (C1), mərhələ müddətləri və xatırlatmalar (C7), dekanlığın batch başlatması (C11), mətnin ictimai doğrulaması (C12).
- Şərhə müəllimin cavab mətni: həll və növbəti versiyanın fərqi yetərlidir.
- Çapın başlığında dil, fənn tipi, qəbul saatları (C10: bazada yoxdur).
- `tenant`-da defolt AI siyasəti (`domain.py:363` ölü oxunuşdur, həmişə `limited` verir): ayrıca qərar istəyir.
- Elektron imza (ASAN İmza / SİMA): damğa bunu açıq deyir.
- R8, R13, P3–P5, `timetable-prep.js` mətnləri (giriş planındakı kimi).

## 3. Yoxlama

**Əmrlər (hər batch-dan sonra):**
- `python -m pytest -q`
- `ruff check . && mypy`
- `for f in frontend/js/*.js; do node --check "$f"; done`
- `python tests/security/test_authz_matrix.py`, fərqə baxmaq, sonra `python -m pytest tests/security -q`
- `python backend/manage.py migrate` və `status` (Batch 2)
- `python tools/queryplan.py --dataset university` (Batch 1, 2, 5)
- `python tools/i18n.py lint` və `stats` (Batch 5; aralıqda yerli `build` testlər üçün)

**Brauzer gəzintisi (Batch 5):**
- Rollar: baş müəllim (rauf), unit müəllimi, kafedra müdiri, dekanlıq, tədris şöbəsi (universitet və fakültə qrantlı), rəhbərlik, tələbə, admin.
- Addımlar:
  1. Layihə → yoxlama siyahısı → bloku düzəlt → saxla.
  2. Dekanlıq qaralamaya şərh yazır → müəllim həll edir.
  3. Göndər → kafedra qaytarır → müəllim düzəldib göndərir.
  4. v3 göndərilib, v4 qaralama → v3 təsdiqlənir (protokolla).
  5. v4 göndərilir → v3 `withdrawn` → v4 təsdiq.
  6. Dərc (bal varkən, icazə ilə) → tələbə görür → çap → QR → doğrulama.
  7. Yeni versiya dərc olunur → köhnə kod «əvəzlənib»; tələbə bildiriş alır.
  8. Batch: əvvəlki semestrdən köçürmə və generator; ELM-2206 «məzmun lazımdır».
  9. Fakültə qrantlı tədris şöbəsi başqa fakültəni görmür.
- Qəbul: JS xətası yoxdur; hər 4xx gözlənilən rədddir; Cədvəlimdə «16-cı həftə» yoxdur; çap və doğrulama 390 px-də üfüqi sürüşmür; üç dildə tərcüməsiz sətir yoxdur.

## 4. Digər proqramlarla sərhəd

- `legacy/r_learning.py`: yalnız tutor marşrutu (S6). Bütövlük proqramı eyni faylda «S1 learning scope» edir: birləşmədə toqquşma mümkündür.
- `modules/journal/service.py`: bir keçid (`has_scores`). Bütövlük proqramı balı `grade_events`-ə köçürəndə bu keçidin içi onundur.
- `tests/security/matrix.json`, `modules/identity/repo.py` (INVENTORY), `docs/privacy/data-inventory.md`: üç proqram da əlavə edir. Birləşmədə `test_authz_matrix.py` yenidən yaradılır.
- Miqrasiyalar yalnız `0251`, `0252` (ehtiyat: `0253`–`0259`).
- Bal və davamiyyət yazısı yoxdur. `refresh_finals` `journal.service`-dir.

## 5. Yoxlanmayan və qalan risk

- Bu plan üçün heç bir test işlədilmədi. Tapıntılar faylların oxunmasına əsaslanır.
- K14-dəki faylların neçə testinin `aligned` tələb edəcəyi sayılmayıb. Batch 1-in ən böyük qeyri-müəyyənliyi budur.
- `dept_head_covers ≡ builder.covers` yalnız oxunuşa görə eynidir. S5-in parametrli testi bunu sübut etməlidir; fərq çıxarsa, jurnalın qaydası əsas götürülür və burada qeyd olunur.
- `UNMEASURABLE` və Bloom fellərinin siyahısını tədris şöbəsi təsdiqləməyib. Ona görə xəbərdarlıqdır (C15).
- Qərar 348 və AzTU-nun sillabus şablonunun mətni təsdiqlənməyib. Saat-kredit qaydası xəbərdarlıqdır (C3).
- Saxlamanın 1,2–2,1 saniyəsinin səbəbi ölçülməyib (S12-də ölçülür).
- Yaradılan i18n kataloqları budaqda commit olunmadığı üçün budağın CI-ı kataloq yoxlamasında düşə bilər. Birləşmədə `build` bunu bağlayır.
- Doğrulama kodu 48 bitdir, dəqiqədə 60 sorğu həddi ilə. Kod yalnız metadata açır; mətn açmır.
