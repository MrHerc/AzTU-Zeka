# Sillabus proqramı: təhlükəsizlik düzəlişləri (2026-12-17)

Əsas: `final-plan.md` (S1–S17, E1–E10) və `decisions.md` (C1–C16). Baza `5b3bf06`.
Üsul: kod oxundu (`modules/syllabus/*`, `legacy/r_academy.py`, `legacy/common.py`, `timetable/builder.py`, `journal/service.py`, `core/security.py`, `core/web.py`, `store.notify`, `comms.notify_email`, miqrasiyalar 0230–0250).
Şübhəli nöqtələr ayrıca nüsxədə, demo serverdə (port 5460) sübut olundu. Sübutlar §2-dədir.
Bu sənəd planı dəyişmir, ona tələb əlavə edir. Fərq olan yerdə bu sənəd əsasdır.
Hər düzəliş: id, təhdid, tələb olunan nəzarət, onu sübut edən test, sahib batch.

## 1. Təhdid modeli: kim nəyi oxuyur və dəyişir

Aktivlər: sillabusun mətni (versiyalar), təsdiq zənciri (`syllabus_steps`, protokol), dərcin fənnə yazdığı qiymətləndirmə sxemi (`courses.grading`, davamiyyət həddi, tutor rejimləri), rəy şərhləri, doğrulama kodu, müəllimin vaxt cədvəli («Cədvəlim»).

| Aktor | Plandan sonra oxuyur | Plandan sonra dəyişir | Boşluq (düzəliş) |
|---|---|---|---|
| Tələbə (yazılıb) | yalnız dərc olunmuş versiya, çap | heç nə | yoxdur (sübut G) |
| Tələbə (yazılmayıb), anonim | heç nə; anonim yalnız `/verify/syllabus/{code}` | heç nə | SA-6 |
| Baş müəllim | öz fənni, bütün versiyalar, şərhlər | saxlayır, göndərir, etiket, şərhi həll edir | SA-1 (özünü təsdiqləyir) |
| Unit müəllimi | fənnin bütün versiyaları | plan: heç nə (S5, S7) | yoxdur |
| Başqa fənnin müəllimi | heç nə (404); kopya mənbəyi kimi dərc olunmuş | heç nə | yoxdur |
| Kafedra müdiri (əhatədə) | hər şey | şərh, təsdiq, qaytarma, batch | SA-1, SA-2 |
| Kafedra müdiri (kənarda) | heç nə (404) | heç nə | yoxdur |
| Dekanlıq, başqa fakültə | **bu gün hər qaralamanı** (sübut B) | plan: şərh 404 | SA-3 |
| Tədris şöbəsi, fakültə qrantlı, kənarda | **hər qaralamanı**; plan: qərar 404 (S5) | heç nə | SA-3 |
| Rəhbərlik | hər şey, oxu | heç nə | SA-5 (generator GET-də) |
| Admin | hər şey, oxu | addım atmır; `tenant.syllabus` ayarı | SA-12 |
| Baza/fayl girişi olan | hər şey | hər şey, iz qalmadan | SA-4 |
| Oğurlanmış sessiya | sahibin gördüyü | sahibin addımları | SA-13, SA-16 |
| XSS (müəllim və ya rəyçi mətni) | qurbanın sessiyası | qurbanın addımları | SA-9, SA-15 |
| CSRF | — | — | SA-16 (mövcud qoruma, test) |

Mövcud və kifayət edən nəzarətlər (dəyişmir, yoxlandı):
- CSRF: `security.py:162` Fetch Metadata / `Origin`; kuki `HttpOnly; SameSite=Lax`.
- CSP: `script-src 'self'`, `object-src 'none'`, `frame-ancestors 'self'` (`web.py:281`). Çap səhifəsində inline skript yoxdur.
- Çap səhifəsində hər dəyər `e()` ilə qaçırılır (`r_academy.py:206-248`).
- Versiya həmişə fənnə bağlı oxunur: `repo.version(c, cid, vid)`.
- Birdəfəlik açar: `DELETE … RETURNING`, 5 dəqiqə, obyektə və növə bağlı (`common.py:311`).
- `PUT /api/admin/settings` yalnız sabit açarları yazır (`r_admin.py:101`): `syllabus_draft_queue`-ya əl çatmır.
- Generator oflayndır: `syllabus_gen.py` LLM çağırmır.
- Yükləmə səthi yoxdur: protokol iki mətn sahəsidir.

## 2. Sübutlar (ayrıca nüsxə, demo server, 2026-12-17)

| # | Addım | Nəticə |
|---|---|---|
| A | rauf (ELM-2105-in baş müəllimi) v1-i göndərir. Ona kafedra 1 üçün `dept_head` qrantı verilir. `POST /api/me/role {dept_head}` → 200. `POST …/versions/1/approve` | **200, `approved`**. Müəllif öz sillabusunu təsdiqlədi. |
| B | Dekanlığın (`nigar`) qrantı fakültə 99-a dəyişdirilir. `GET /api/syllabi/1` (fakültə 1-in fənni) | **200**: `approved`, dərc olunmamış versiyanın 6 nəticəsi və addımları oxunur. |
| D | Rəhbərlik `GET /syllabus/8` (heç bir versiyası olmayan fənn) | **200**: generatorun «Saxlanmamış ilk layihə»si rəsmi səhifə kimi göstərilir. |
| E | Həmin dekanlıq `GET /syllabus/1` | 403 (marşrutda `office` yoxdur). S11 rolu əlavə edəndə B çapda da açılır. |
| G | Tələbə: `GET /api/syllabi/1` 403; dərcsiz fənnin çapı 404; `?v=1` 404 | Düzgün. |
| H | Anonim `GET /syllabus/1` | 401. Düzgün. |

Oxunuşla tapılan (işlədilməyib): SA-2 (yan təsirlər statusdan əvvəl yazılır, `service.py:201-212`), SA-8 (`repo.students` bitmiş yazılışları da qaytarır, `repo.py:194`; qeyd bildirişə `Lit`-siz düşür, `service.py:218`).

## 3. Düzəlişlər

Prioritet: **P0** icazə və bütövlük (batch bitmədən bağlanır), **P1** məxfilik və sui-istifadə, **P2** möhkəmləndirmə.

### SA-1 (P0). Müəllif öz sillabusunu təsdiqləyir və ya dərc edir — sübut A

- **Təhdid.** Baş müəllim həm də `dept_head` (və ya `academic_office`) qrantına malikdir. Rolu dəyişir və öz versiyasını təsdiqləyir. `_actions` yalnız əhatəyə baxır (`service.py:181`). İki göz qaydası yoxdur. Dərc fənnin qiymətləndirmə sxemini dəyişir.
- **Nəzarət.**
  - `approve`: istifadəçi versiyanın müəllifidirsə (`v.author_id`) və ya fənnin baş müəllimidirsə, Batch 1-də 403 «Öz sillabusunuzu təsdiqləyə bilməzsiniz». Batch 2-də (S14) yalnız `protocol_no` və `protocol_date` ilə keçir: ikinci göz kafedra iclasıdır (real təcrübə: müdir öz sillabusunu iclasın protokolu ilə imzalayır). Audit: `syllabus_self_approve`.
  - `publish`: dərc edən versiyanın müəllifi və ya fənnin baş müəllimi ola bilməz. 403. İstisna yoxdur.
  - `return`: məhdudiyyət yoxdur (zərərsizdir).
  - `_actions` eyni qaydanı oxuyur: düymə görünmür.
  - Batch layihəsində `author_id` baş müəllimdir: qayda onu da tutur.
- **Test** (`test_syllabus_workflow.py`): müəllimə `dept_head` qrantı verilir → öz versiyasına `approve` 403, `actions`-da `approve` yoxdur; başqa müəllimin versiyasına 200. Batch 2: protokolla 200 və `syllabus_self_approve` audit sətri; protokolsuz 400. Müəllif `academic_office` sessiyasında `publish` → 403.
- **Sahib.** Batch 1 (S1/S5), Batch 2 (S14).

### SA-2 (P0). Addım atomar deyil: yan təsirlər statusdan əvvəl yazılır

- **Təhdid.** `act` statusu oxuyur, sonra `publish_course`, `refresh_finals`, `freeze_tags` yazır, ən sonda statusu dəyişir (`service.py:201-214`). K10-un şərtli `UPDATE`-i sonda 0 sətir dəyişsə və cavab *qaytarılsa* (raise olunmasa), `after()` commit edir: fənnin sxemi və yekun ballar dəyişib, versiya isə dərc olunmayıb. İki paralel dərc və ya dərc + yeni göndərmə bunu verir.
- **Nəzarət.**
  - `act` ilk sətirdə yazı kilidini götürür (`BEGIN IMMEDIATE`; imtahanın `repo.lock(c)` nümunəsi), sonra versiyanı, statusu və «cari versiya» şərtini (S1) oxuyur.
  - Şərtli `set_status` hər yan təsirdən əvvəl işləyir. 0 sətirdə `HTTPError(409)` *raise* olunur (rollback), qaytarılmır.
  - `withdraw` (S1), `verify_code`, `digest` (SA-4), addım sətri, audit və bildirişlər eyni tranzaksiyadadır.
  - Marşrut `TX_GUARD`-dan azad edilmir.
- **Test** (`test_syllabus_workflow.py`): iki bağlantı; birincisi v5-i dərc edir, ikincisi köhnə oxunuşla v4-ü dərc etməyə çalışır → 409; `courses.grading` v5-inkidir; v4 üçün `syllabus_steps`, `audit`, `notifications` sətri yoxdur. Vahid test: `set_status` 0 sətir qaytaranda `publish_course` çağırılmayıb (monkeypatch sayğacı).
- **Sahib.** Batch 1 (S1).

### SA-3 (P0). Dərc olunmamış mətn əhatədən kənar oxunur — sübut B

- **Təhdid.** `may_read` `journal.READERS`-i (`office`, `academic_office`, `leader`, `admin`) hər fənnə buraxır. Başqa fakültənin dekanlığı və fakültə qrantlı tədris şöbəsi hər qaralamanı, qaytarma qeydini, fərqi oxuyur. Plan (K2) oxunu dəyişmir, amma üç yeni səth əlavə edir: çapda `office`, şərhlər, işçi üçün «Cədvəlim». Yazı 404, oxu 200 olur: eyni obyekt üçün iki qayda.
- **Nəzarət.** Sillabus öz oxu qaydasını alır, `journal.can_read_course`-dan ayrılır:
  - `may_read(c, user, cid)` = fənnin müəllimi (baş və ya aktiv unit) **və ya** `builder.covers(builder.scope_of(c, user), repo.course_scope(c, cid))` **və ya** rol `leader`/`admin`.
  - Bu, `dept_head` üçün bugünkü nəticəni verir (S5-in parametrli testi), `office` və `academic_office` üçün əhatə tələb edir.
  - Əhatədən kənar işçi dərc olunmuş versiyanı oxuyur: `GET /api/courses/{id}/syllabus` və çap səhifəsi (tələbə yolu kimi, yalnız `published`). SEC-8D5-1 dəyişmir.
  - Əhatədən kənar: `GET /api/syllabi/{id}`, `/versions/{vid}`, `/diff`, `/notes`, `/frameworks`, `/api/timetable/courses/{id}/mine` → 404. Fərq yoxdur: mövcud olmayan fənn də 404.
  - Bir funksiya: oxu, addım, şərh və `mine` eyni `_covers`-i çağırır.
- **Test** (`tests/security/test_syllabus_scope.py`, parametrli): rollar × {əhatədə, kənarda} × marşrutlar (yuxarıdakı 6 GET, 4 addım, şərh POST) → gözlənilən kod cədvəli. Kənar dekanlıq: API 404, çap dərc olunmuş versiyanı verir, qaralamalı fəndə 404. `leader` və `admin` hər yerdə 200 oxuyur, hər yazıda 403. `test_authz_matrix.py` yaşıl.
- **Sahib.** Batch 1 (S5). Çap hissəsi Batch 2 (S11).

### SA-4 (P0). Dərc olunmuş mətn izsiz dəyişdirilə bilər

- **Təhdid.** `0230` «versiya heç vaxt dəyişmir» deyir, amma bunu heç nə məcbur etmir. Planın SHA-256-sı hər göstərişdə `data`-dan yenidən hesablanır: bazada mətni dəyişən şəxs yeni, «düzgün» heş alır. Etiketlər, addımlar və protokol heşə daxil deyil. `syllabus_steps` silinə və dəyişdirilə bilir.
- **Nəzarət.**
  - `0251`-də triggerlər (`0301`-in nümunəsi): `syllabus_versions`-də `data`, `course_id`, `version`, `created_at` heç vaxt `UPDATE` olunmur; `tags` yalnız `OLD.status='draft'` olanda; statusu `draft` olmayan sətir `DELETE` olunmur. `syllabus_steps`: `UPDATE` və `DELETE` yoxdur.
  - `syllabus_versions.digest TEXT` (`0251`): dərcdə yazılır. SHA-256, kanonik JSON üzərində: fənnin kodu, versiya, `data`, `tags`, `protocol_no`, `protocol_date`, `submit` və `approve` addımlarının `(action, user_id, at)` sırası. `digest` də triggerlə dəyişməzdir (`OLD.digest IS NOT NULL`).
  - Eyni heş `syllabus_publish` audit sətrinə və `publish` addımının qeydinə yazılır: bazanı dəyişən üç yeri uyğunlaşdırmalıdır.
  - Çap və doğrulama heşi yenidən hesablayır. Fərq varsa: «Bütövlük yoxlaması keçmədi», «qüvvədədir» yazılmır, QR çap olunmur, `ops.check` üçün audit sətri `syllabus_integrity`.
  - Çapdakı 16 simvol bu `digest`-in başlanğıcıdır.
  - `0251` mövcud `published` sətirlərə `digest` yazmır (SQL kanonik JSON qura bilmir): `store.init()` bir dəfə, boş olanlara yazır və audit edir.
  - Uyğunlaşdırılacaq yerlər: `tools/queryplan.py:261` (dərc olunmuş `data`-nı yazır) və `tests/integration/test_frameworks.py:662` (versiya silir) triggeri `tamper()` köməkçisi ilə söndürüb-yandırır.
- **Test** (`tests/integration/test_syllabus_integrity.py`): göndərilmiş versiyanın `data`-sına `UPDATE` → `sqlite3.IntegrityError`; `syllabus_steps`-ə `DELETE` → xəta. `tamper()` ilə bir bayt dəyişir → doğrulama səhifəsi «Bütövlük yoxlaması keçmədi» göstərir, «qüvvədədir» yoxdur; çapda `<svg` yoxdur. Dəyişməmiş versiyada çapdakı 16 simvol = doğrulamadakı = audit sətrindəki heşin başlanğıcı. `tests/migration` yaşıl.
- **Qalan risk.** Audit jurnalı zəncirli deyil: baza girişi olan üç yeri də dəyişə bilər. Saatlıq şifrəli nüsxələr müqayisə mənbəyidir. Zəncir bütövlük proqramının işidir.
- **Sahib.** Batch 2 (0251, S11).

### SA-5 (P1). Versiyasız fənnin çapı generatoru hər oxucu üçün işlədir — sübut D

- **Təhdid.** `printable` versiya olmayanda `build_syllabus` çağırır (`service.py:155-160`). Hər oxucu (plandan sonra `office` də) `GET` ilə generatoru işlədir və uydurulmuş mətni universitetin başlığı ilə rəsmi sənəd kimi görür və çap edir. CPU sui-istifadəsi və saxta sənəd.
- **Nəzarət.** Versiya yoxdursa, saxlanmamış layihəni yalnız `may_write` görür. Qalanlar 404 «Sillabus hələ hazırlanmayıb» alır. Saxlanmamış layihənin çapında başlıq, QR və təsdiq bloku yoxdur, damğa «QARALAMA — saxlanmayıb».
- **Test** (`test_syllabus_pages.py`): rəhbərlik, dekanlıq, unit müəllimi versiyasız fənnin çapında 404 alır və `build_syllabus` çağırılmır (monkeypatch); baş müəllim 200 və «saxlanmayıb» görür.
- **Sahib.** Batch 2 (S11).

### SA-6 (P1). Doğrulama səhifəsi

- **Təhdid.** Kodun sadalanması; metadatadan artıq məlumat; `Host` başlığı ilə saxta QR ünvanı; `GET`-in yazı etməsi; indeksləşmə.
- **Nəzarət.**
  - Kod: 12 simvol, `secrets`, Crockford base32 əlifbası (60 bit; O/0, I/1 qarışmır). Köhnə sətirlər üçün `0251`-in 12 hex simvolu (48 bit) qalır.
  - Marşrut əvvəl `LIMITS["verify"].hit(req.ip)`, sonra format yoxlaması (`^[0-9A-Z]{12}$`, `upper()`-dən sonra). Formata uymayan kod bazaya getmir. Naməlum və formatsız kod eyni 404 səhifəsini verir.
  - Kod yalnız dərcdə yaranır. `GET` (çap, API, doğrulama) heç vaxt kod yaratmır və heç nə yazmır.
  - Səhifə yalnız E6-nın sahələrini göstərir. Müəllim, müəllif, təsdiq edən, qeyd, nəticə mətni, kafedra yoxdur.
  - Başlıqlar: `Cache-Control: no-store`, `X-Robots-Tag: noindex, nofollow`.
  - QR ünvanı yalnız `BASE_URL["value"]`-dan qurulur, `Host`-dan yox.
  - Axtarış qismən unikal indekslə gedir.
- **Test** (`test_syllabus_pages.py`): planın testləri, üstəgəl: cavabda baş müəllimin, müdirin və dərc edənin `full_name`-i, heç bir nəticə mətni və qaytarma qeydi tapılmır; `Host: evil.example` ilə çapda və doğrulamada `evil.example` yoxdur; formatsız kod 404 və `syllabus_versions`-ə sorğu getmir (sorğu sayğacı); iki başlıq var; `draft/submitted/approved/withdrawn` sətirlərində `verify_code IS NULL`; doğrulamadan sonra `audit`, `events` sətir sayı dəyişmir; `tools/queryplan.py` doğrulamanı tam skansız göstərir.
- **Qəbul olunan.** 60 sorğu/dəqiqə `req.ip` üzrədir; sənəd doğrulaması ilə eyni sayğacdır. Kod yalnız metadata açır.
- **Sahib.** Batch 2 (S11).

### SA-7 (P1). Çap səhifəsi və birdəfəlik açar

- **Təhdid.** (a) `_key_user` istifadəçini `users.role` (əsas rol) ilə qaytarır, sessiyanın rolu ilə yox (`common.py:317`). Açar marşrutu işçilərə açılsa, əsas rolu `academic_office` olan şəxsin açarı bütün universiteti əhatə edər, sessiyası dar olsa da. (b) Köhnə dərc olunmuş, `withdrawn` və qaralama versiyalar etibarlı sənəd kimi çap olunur. (c) Yeni sahələr (`aim`, protokol, fakültə, kafedra, ixtisas, adlar) qaçırılmaya bilər.
- **Nəzarət.**
  - `POST /api/syllabus/{cid}/link` yalnız `teacher` qalır. İşçi çapı kuki ilə açır (E2-dən eyni mənşəli keçid). Bu qayda `r_academy.py`-da şərhlə yazılır.
  - Statusa görə görünən nişan: `draft/submitted/approved/returned` → «QARALAMA — dərc olunmayıb»; `withdrawn` → «GERİ GÖTÜRÜLÜB»; daha yeni dərc varsa → «ƏVƏZLƏNİB: qüvvədə olan versiya N». QR və doğrulama kodu yalnız `published` sətirdə.
  - Hər yeni dəyər `e()` ilə; `protocol_no`-dan idarəedici simvollar silinir; tarix `docs.dmy` ilə yenidən formatlanır, sətir kimi ötürülmür.
  - Dərc olunmamış versiyanın cavabı `no-store`-dur (mövcud: `web.py:418`; test təsdiqləyir).
- **Test** (`test_syllabus_pages.py`): hər mətn sahəsinə (`aim`, nəticə, mövzu, komponent adı, `late_policy`, `ai_note`, ədəbiyyat, `protocol_no`, fənn adı, kafedra adı) `"><img src=x onerror=alert(1)>` yazılır → çapda `<img src=x` tapılmır, `&lt;img` var. `office` sessiyası `POST /link` 403. Köhnə dərc olunmuş versiyanın çapında «ƏVƏZLƏNİB» var; `withdrawn`-da QR yoxdur.
- **Sahib.** Batch 2 (S11, S14).

### SA-8 (P1). Bildirişlər, e-poçt, push

- **Təhdid.** (a) Dərc bildirişinin gövdəsi bu gün `note`-dur: bal varkən icazənin səbəbi müəllifə və e-poçta gedir (`service.py:218`; plan düzəldir). (b) İstifadəçinin yazdığı qeyd `Lit`-siz saxlanır: kataloq açarına bərabər mətn tərcümə olunur. (c) C6: `repo.students` bitmiş yazılışları (`enrollments.end_date`) və deaktiv hesabları da götürür. (d) Böyük fənndə yüzlərlə bildiriş dərc tranzaksiyasının içindədir. (e) Push kanalı (classroom proqramı) mətni üçüncü tərəfin push xidmətinə daşıyır.
- **Nəzarət.**
  - Bildirişdə istifadəçi mətni yalnız qaytarmada və yalnız `Lit(note)` kimi. Fənnin adı və kodu da `Lit`.
  - `publish`, `approve`, şərh bildirişlərində `note`, icazə səbəbi və şərh mətni yoxdur: nə başlıqda, nə gövdədə, nə keçiddə, nə `mail_outbox`-da.
  - C6 alıcıları: `end_date IS NULL OR end_date >= bu gün` və `users.status='active'`. Bir sorğu.
  - Alıcılar təkrarsızdır; addımı atan özünə bildiriş almır; əhatədən kənar heç kim almır (S2).
  - Dərc 1 000 yazılışlı fəndə `ZEKA_TX_GUARD` altında keçir. Keçmirsə, tələbə bildirişləri növbəyə yazılır və `syllabus.drafts` kimi job göndərir.
  - Birləşmə şərti (comms/push): sillabus növündə push yalnız başlığı daşıyır; qaytarma qeydi push yükünə düşmür.
  - Keçid həmişə tam ədəd id-dən qurulan daxili yoldur.
- **Test** (`test_syllabus_workflow.py`): planın S2 testləri, üstəgəl: icazə ilə dərcdən sonra `notifications` və `mail_outbox` sətirlərində səbəb mətni yoxdur; qaytarma qeydi «Qaralama» (kataloq açarı) olanda `en` dilində də «Qaralama» qalır; `end_date` keçmiş tələbə və deaktiv tələbə sətir almır; 1 000 yazılışla dərc 200 (TX guard); addımı atan alıcılarda yoxdur. Birləşmədə: push yükündə qeyd mətni yoxdur.
- **Sahib.** Batch 1 (S2); push şərti birləşmədə.

### SA-9 (P1). Bölmə şərhləri (S4)

- **Təhdid.** IDOR (`nid` başqa fənnin şərhidir; `version` başqa fənnin versiyasıdır); saxlanmış XSS (rəyçi mətni müəllimin sessiyasında); bildiriş seli; rəyin sonradan dəyişdirilməsi; əhatədən kənar oxu.
- **Nəzarət.**
  - Hər sorğu fənnə bağlıdır: `WHERE id=? AND course_id=?`; `version` `repo.version(c, cid, vid)` ilə və `withdrawn` deyil.
  - `section` `domain.SECTIONS` siyahısındandır; `item` ≤ 100, idarəedici simvolsuz; `text` 2–1000, boşluqlar normallaşır.
  - Mətn yalnız `html` şablonu ilə göstərilir: `raw()` və Markdown yoxdur. i18n lüğətində `Lit`.
  - Şərh redaktə olunmur və silinmir: belə marşrut yoxdur. Həll birdəfəlikdir (`resolved_at IS NULL` şərti ilə `UPDATE`); ikinci həll 409.
  - Müəllifin rolu sessiyanın roludur və sətirdə saxlanır.
  - Oxu SA-3 qaydası ilə: fənnin müəllimləri, əhatədəki üç rol, `leader`, `admin`. Kənar 404.
  - Sürət: `LIMITS["syllabus_note"] = RateLimiter(30, 600)` istifadəçi üzrə; fənn üzrə 200 açıq şərh (plan).
  - Bildiriş birləşdirilir: baş müəllimin həmin fənn üçün oxunmamış şərh bildirişi varsa, yenisi yazılmır.
  - Audit sətri: fənn, versiya, bölmə, şərhin id-si. Mətn audita yazılmır.
- **Test** (`tests/integration/test_syllabus_notes.py`): planın testləri, üstəgəl: A fənninin `nid`-i B fənninin yolunda `resolve` → 404; B-nin `version`-u A-ya şərhdə → 400; `section="x"` → 400; 31-ci şərh 10 dəqiqədə → 429; ard-arda 5 şərh → müəllimdə 1 oxunmamış bildiriş; ikinci `resolve` → 409; `PUT`/`DELETE` marşrutu yoxdur (405/404, `matrix.json`); audit sətrində şərhin mətni yoxdur. Brauzer testi SA-15-dədir.
- **Sahib.** Batch 2 (S4, 0251).

### SA-10 (P1). «Cədvəlim» işçi üçün (S9)

- **Təhdid.** `my_course` `user["id"]`-nin vaxtlarını oxuyur; plan işçiyə baş müəllimin vaxtlarını açır. Vaxt cədvəli və dekanlığın qaytarma qeydi şəxsi iş məlumatıdır. `course_access` işçini əhatəsiz buraxır (`common.py:345`).
- **Nəzarət.**
  - Rollar: `teacher`, `dept_head`, `office`, `academic_office`. İşçi SA-3 qaydası ilə, kənarda 404. `course_access` bu marşrutda işçi üçün işlədilmir.
  - Unit müəllimi yalnız öz vaxtlarını görür, baş müəlliminkini heç vaxt.
  - `return_note` yalnız vaxtın sahibinə və `office`-ə qaytarılır; qalanlara `null`.
  - Cavabda başqa müəllimin adı, e-poçtu, id-si yoxdur.
- **Test** (`test_syllabus_timetable.py`): planın testləri, üstəgəl: unit müəlliminin cavabındakı `cells` öz vaxtlarıdır (baş müəllimin vaxtları fərqli qurulur); `dept_head` üçün `return_note` `null`; kənar `office` 404; `leader` 403.
- **Sahib.** Batch 1 (S9).

### SA-11 (P1). Batch layihələri (S10)

- **Təhdid.** Job başqasının adından (`author_id` = baş müəllim) versiya yazır; mənbə səhv seçilsə, başqa müəllimin dərc olunmamış etiketləri və ya mətni köçürülər.
- **Nəzarət.**
  - Mənbə yalnız qaydadan gəlir: eyni kod, əvvəlki semestr (`teaching_start` kiçik), ən son `published`. Sorğudan və ya növbədən mənbə id-si oxunmur.
  - Etiketlər yalnız mənbə versiyasının dondurulmuş `tags`-indən. `live_map` ehtiyatı yalnız baş müəllim mənbə fənnini oxuya biləndə (mövcud qayda `_copy`-da qalır).
  - `source` yalnız `{kind, course_id, code, name, term, version}` saxlayır.
  - Audit: `syllabus_drafted`, aktor `None`, mənbə ilə. Növbəyə yazan şəxs `syllabus_drafts_queued`-da qalır.
  - Növbə yalnız çağıranın əhatəsindəki fənləri alır (mövcud `_overview`); job hər fənni yenidən yoxlayır.
- **Test** (`test_syllabus_drafts.py`): planın testləri, üstəgəl: eyni kodun *sonrakı* semestrində dərc olunmuş sillabus mənbə olmur; mənbənin dondurulmuş etiketi olmayanda və baş müəllim onu oxuya bilməyəndə layihənin xəritəsi boşdur; `dept_head` başqa kafedranın fənnini növbəyə yaza bilmir (`queued` 0, növbədə id yoxdur).
- **Sahib.** Batch 1 (S10).

### SA-12 (P1). Qapı və universitet parametrləri (S3)

- **Təhdid.** Müştərinin göndərdiyi `checks`-ə etibar; `override`-ın blokları keçməsi; qaydanın səssiz dəyişdirilməsi ilə dərcin dayandırılması və ya zəiflədilməsi.
- **Nəzarət.**
  - `_gate` yalnız bazadakı `data` və `tags`-i oxuyur. Sorğunun gövdəsindən yalnız `note`, `override`, protokol oxunur.
  - `override` yalnız «bal var» blokunu açır. C2 blokları heç bir bayraqla keçilmir.
  - `tenant.syllabus` yalnız `admin` marşrutu ilə dəyişir, aralıqlar yoxlanır (1–60, 1–20, 0–50), audit sətri köhnə və yeni dəyəri saxlayır.
  - `checks.items[].text`-də istifadəçi mətni `Lit`-dir.
  - `where` yalnız sahənin yoludur (rəqəm və sabit adlar): mətn daşımır.
- **Test** (`test_syllabus_workflow.py`, `test_syllabus_validation.py`): `override: true` ilə bloklu versiyanın dərci 409; gövdədə `checks: {"blocked": false}` göndərilsə də 409; `academic_office` `tenant.syllabus`-u dəyişə bilmir (403); dəyişiklikdən sonra auditdə köhnə və yeni dəyər var; hər `where` `^[a-z_]+(\.\d+(\.[a-z_]+)?)?$`-ə uyur.
- **Sahib.** Batch 1 (S3).

### SA-13 (P1). Bal varkən dərc (bütövlük proqramı ilə sərhəd)

- **Təhdid.** Oğurlanmış və ya sui-istifadə edən `academic_office` sessiyası icazə qutusu ilə sxemi dəyişir; `refresh_finals` yekun balları yenidən hesablayır. İz yalnız sərbəst mətnli audit sətridir.
- **Nəzarət.**
  - `syllabus_publish_override` audit sətri: səbəb, əvvəlki və yeni `courses.grading`-in SHA-256-sı, əvvəlki və yeni davamiyyət həddi, təsirlənən tələbə sayı.
  - Cavabda və bildirişdə səbəb yoxdur (SA-8).
  - Sxem dəyişməyibsə (əvvəlki = yeni `grading` və hədd), `refresh_finals` çağırılmır və icazə tələb olunmur: lazımsız yenidən hesablama yoxdur.
  - Bal yazısı yalnız `journal.service` ilə (plan). Birləşmədən sonra hər dəyişən yekun bal bütövlük proqramının `grade_events` zəncirinə düşməlidir: birləşmə testi.
- **Test** (`test_syllabus_workflow.py`): icazə ilə dərcdən sonra audit sətrində iki heş və say var; mətni eyni, yalnız ədəbiyyatı dəyişən versiyanın dərci bal varkən icazəsiz 200 qaytarır və `refresh_finals` çağırılmır. Birləşmədə: `grade_events`-də dərcə bağlı sətirlər var.
- **Qalan risk.** Təkrar parol təsdiqi (step-up) kodda yoxdur. Əlavə olunsa, bu addım ilk istifadəçisidir.
- **Sahib.** Batch 1 (S3); zəncir birləşmədə (integrity).

### SA-14 (P2). Sorğu planları və resurs sui-istifadəsi

- **Təhdid.** Hər saxlama yeni versiyadır: `state()` bütün versiyaları qaytarır və cavab sonsuz böyüyür. `POST /draft`, `/copy`, `/generate` generatoru işlədir və 2 işləyici yuvasını tuta bilir. Yeni siyahılar tam skan edə bilər.
- **Nəzarət.**
  - `state().versions` son 50 versiya + `versions_total`.
  - `POST /api/syllabi/{id}/draft`, `/copy` və `/api/syllabus/{cid}/generate`: `LIMITS["ai"]` istifadəçi üzrə (30/dəq).
  - `PUT` gövdəsi 200 KB (mövcud); `diff` yalnız iki versiyanı oxuyur (mövcud).
  - İndekslər: `syllabus_notes(course_id, resolved_at)`, `verify_code` qismən unikal; `waiting_days` səhifə üçün bir sorğu (`idx_syllabus_steps_version`).
  - `tools/queryplan.py`: şərh siyahısı, doğrulama, işçi ilə `mine`, `dept_head` ilə icmal, fakültə qrantlı tədris şöbəsi ilə növbə (plan S17) — hamısı tam skansız.
- **Test** (`tests/load/test_query_plans.py`, `test_syllabus.py`): 60 versiyalı fəndə `versions` 50, `versions_total` 60; 31-ci `draft` bir dəqiqədə 429; universitet verilənlərində yeni marşrutlar skansız.
- **Sahib.** Batch 1 (hədlər), Batch 5 (S17, planlar).

### SA-15 (P1). Yeni ekranlarda XSS (E1–E4)

- **Təhdid.** Müəllimin mətni kafedra müdirinin, tədris şöbəsinin, rəhbərliyin sessiyasında; rəyçinin şərhi müəllimin sessiyasında; fərq siyahısında köhnə və yeni dəyər; serverin `where`-i seçici kimi.
- **Nəzarət.**
  - Hər dəyər `html` şablonu ilə. Yeni kodda `raw()` yalnız sabit işarələmə üçün. Şərh, qeyd, fərq dəyərləri Markdown-dan keçmir.
  - `err.data.where` seçiciyə birbaşa yapışdırılmır: sabit xəritə ilə `data-where` atributuna çevrilir (`CSS.escape`).
  - Bildirişin keçidi yalnız `/` ilə başlayan daxili yoldur (mövcud `core.js` qaydası; test təsdiqləyir).
- **Test** (`tests/e2e/syllabus.js`): nəticə, mövzu, şərh, qaytarma qeydi, `protocol_no` sahələrinə `"><img src=x onerror=window.__x=1>` yazılır; E1, E2, E3 (fərq pəncərəsi daxil), E4 açılır → `window.__x` təyin olunmayıb, konsolda CSP pozuntusu və xəta yoxdur. `grep -n "raw(" frontend/js/syllabus.js` yeni sətirlərdə dəyişən daşımır (baxışda yoxlanır).
- **Sahib.** Batch 4 (S12, S16).

### SA-16 (P1). Sessiya, CSRF, prod rejimi, marşrut cədvəli

- **Təhdid.** Yeni marşrutun `GET` ilə vəziyyət dəyişməsi; kənar saytdan `POST`; demo marşrutunun prod-da qalması; rolun sessiyadan yox, `users.role`-dan oxunması.
- **Nəzarət.**
  - Hər vəziyyət dəyişikliyi `POST`/`PUT`-dur və gövdəni `req.json()` ilə oxuyur. `GET` heç nə yazmır (SA-6).
  - İcazə həmişə sessiyanın rolu ilə (`req.user["role"]`) və `builder.scope_of(c, req.user)` ilə.
  - Yeni marşrutların heç biri `demo=True` deyil; hamısı `matrix.json`-dadır; `/verify/syllabus/{code}` yeganə `auth=False` marşrutdur.
  - Prod: `ZEKA_MODE=prod`-da tam axın parol sessiyası ilə işləyir; səhifələrdə «DEMO» yoxdur (S15); `0251` prod bazasında keçir.
- **Test** (`tests/security/`): `Sec-Fetch-Site: cross-site` ilə `POST …/approve`, `…/publish`, `…/notes`, `…/notes/{nid}/resolve`, `/api/syllabi/drafts` → 403, vəziyyət dəyişməyib. `matrix.json`-da yeni marşrutların rolları planın cədvəlinə bərabərdir. Prod rejimli test: göndər → təsdiq → dərc → doğrulama 200; cavablarda «DEMO» yoxdur. `teacher` əsas rollu şəxs `dept_head` sessiyasında şərh yazır → sətirdə rol `dept_head`-dir.
- **Sahib.** Hər batch öz marşrutu üçün; prod testi Batch 5 (S17).

### SA-17 (P1). Şəxsi məlumat: INVENTORY və saxlama

- **Təhdid.** Yeni sütunlar inventardan kənarda qalır; şərh mətnində şəxs haqqında yazı; doğrulama səhifəsində ad.
- **Nəzarət.**
  - `identity/repo.INVENTORY` və `docs/privacy/data-inventory.md`: `syllabus_notes.author_id` (K, ixrac şərti: müəllif), `syllabus_notes.resolved_by` (K), `syllabus_notes.text` (K; müəllifin ixracında). Əsas: rəy təsdiq qeydinin hissəsidir, `syllabus_steps` ilə eyni qayda.
  - `protocol_no`, `protocol_date`, `verify_code`, `digest` şəxsi deyil: inventar sənədində «şəxsi deyil» kimi adı çəkilir.
  - Saxlama: şərhlər və addımlar versiya ilə birlikdə saxlanır (akkreditasiya sübutu). `retention.purge` onlara toxunmur: sənəddə yazılır.
  - Doğrulama səhifəsində şəxs yoxdur (SA-6). Çapdakı adlar vəzifə adlarıdır və yalnız daxil olmuş istifadəçiyə görünür.
  - Generator oflayn qalır. LLM əlavə olunarsa, `identity/privacy.allowed` razılığı tələb olunur; batch job-un razılıq verən istifadəçisi yoxdur, ona görə job heç vaxt LLM çağırmır.
- **Test**: `tests/integration/test_privacy.py` yaşıl (yeni sütunlarla); şərh yazan şəxsin öz məlumat ixracında şərhi var, başqasınınkı yoxdur; `tests/unit/test_layers.py`-ə bir sətir: `legacy/syllabus_gen.py` `llm_chat` idxal etmir.
- **Sahib.** Batch 2 (S4, 0251).

### SA-18 (P2). Tutor siyasəti (S6)

- **Təhdid.** Siyasət yalnız ayar marşrutunda yoxlanır; başqa yazı yolu (`publish_course`-dan sonra birbaşa `UPDATE`, alətlər marşrutu) onu keçə bilər.
- **Nəzarət.** Yoxlama `syllabus.service.tutor_policy`-dədir və `tutor_ask` də onu oxuyur: dərc olunmuş siyasət `forbidden`-dirsə, `courses.tutor_locked` nə olursa olsun tələbə cavab almır.
- **Test** (`test_syllabus_workflow.py`): `forbidden` dərcdən sonra `courses.tutor_locked` testdə 0 edilir → tələbənin `tutor_ask`-ı yenə rədd olunur.
- **Sahib.** Batch 1 (S6).

## 4. Batch üzrə xülasə

| Batch | Düzəlişlər |
|---|---|
| 1 | SA-1 (403), SA-2, SA-3 (API), SA-8, SA-10, SA-11, SA-12, SA-13, SA-14 (hədlər), SA-18 |
| 2 | SA-1 (protokolla), SA-3 (çap), SA-4, SA-5, SA-6, SA-7, SA-9, SA-17 |
| 4 | SA-15 |
| 5 | SA-14 (planlar), SA-16 (prod testi) |
| Birləşmə | SA-8 (push yükü), SA-13 (`grade_events`) |

Miqrasiya: hamısı `0251`-ə sığır (şərhlər, `verify_code`, `digest`, triggerlər). `0252` protokoldur. Yeni nömrə lazım deyil.

## 5. Qəbul olunan və dəyişməyən

- Dərc olunmuş sillabus universitet daxilində açıqdır (SEC-8D5-1). Yazılmamış tələbə yenə 404 alır (daha sərtdir, dəyişmir).
- `leader` və `admin` hər qaralamanı oxuyur. Admin onsuz da bazaya çatır.
- Doğrulama kodu sirr deyil: çap olunur. Yalnız metadata açır.
- Qaytarma qeydi müəllifə e-poçtla da gedir (SMTP qurulubsa). Bu, məqsədidir.
- `/api/frameworks/coverage` SEC-FW-2 ilə qalır.

## 6. Yoxlanmayan və qalan risk

- Yalnız A, B, D, E, G, H işlədildi. SA-2 (yarış), SA-8, SA-10, SA-11 oxunuşa əsaslanır.
- SA-3-ün `dept_head` üçün bugünkü nəticəni dəyişmədiyi sübut olunmayıb: S5-in parametrli testi göstərməlidir.
- SA-4-ün triggerlərinin toxunduğu yerlər yalnız `grep` ilə sayılıb (2 yer). Tam dəst işlədilməyib.
- 1 000 bildirişin TX guard altında keçməsi ölçülməyib.
- Demo-da bir fakültə var: çoxfakültəli əhatə yalnız qrantı əl ilə dəyişməklə yoxlandı.
- Audit jurnalı zəncirli deyil; baza girişi olan şəxsə qarşı sübut saatlıq nüsxələrdən asılıdır.
- Step-up (təkrar parol) yoxdur: oğurlanmış `academic_office` sessiyası icazə ilə dərc edə bilər; iz audit sətridir.
- Push kanalının yükü bu budaqda yoxdur: şərt yalnız birləşmədə yoxlana bilər.
