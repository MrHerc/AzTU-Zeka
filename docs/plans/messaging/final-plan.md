# Messaging (Task 52): yekun plan

Tarix: 2026-12-21. Mənbələr: `docs/plans/messaging/decisions.md` (qərarlar 1–29), kod (hər iddia aşağıda fayl:sətirlə,
baza `9aee4f5`), `docs/plans/classroom/final-plan.md` (eyni forma), `docs/handover.md` (qənaət rejimi: tam dəst hər
paketdə bir dəfə).

Bu sənəd `decisions.md`-ni əvəz etmir. §1-dəki düzəlişlər istisnadır: ziddiyyətdə bu sənəd əsasdır.

## 0. Girişlərin kodla yoxlanması

| İddia | Kodda | Nəticə |
|---|---|---|
| Forum və şəxsi tutor sualları var | `legacy/r_learning.py:412`, `:494`, `teacher_questions` | doğrudur, toxunulmur |
| Tapşırığın şəxsi şərh zənciri və sinif elanları var | `classwork/service.py:1145–1187`, `:1757–1860`, `0503` | doğrudur, toxunulmur |
| Bildiriş: tətbiqdaxili, e-poçt, push, sakit saat | `legacy/store.py:188`, `comms/service.py:59`, `:460`, `comms/domain.py:103–124` | doğrudur |
| S1 əhatəsi | `journal/service.py:478` `unit_scope`, `classwork/service.py:59` `scope`, `:1391` `scopes` | doğrudur |
| Fayl yoxlaması | `classwork/filecheck.py:81`, xam yükləmə `classwork/routes.py:290–328`, `core/web.py:240` | doğrudur |
| INVENTORY və saxlama | `identity/repo.py:366`, `identity/privacy.py:38`, `legacy/periodic.py:61` | doğrudur |
| **«Ofis saatları yoxdur»** | `0340_office_hours.sql`, `modules/qa/office_hours.py`, `qa/routes.py:83–122`, `frontend/js/qa.js:101`, NAV `shell.js:29`, `:36`, xatırlatma `periodic.py:128` | **yanlışdır: Task 34-də qurulub** (§1.1) |
| Müəllim↔tələbə birbaşa söhbət, sinif kanalı | yoxdur | doğrudur, qurulur |

## 1. Planın yoxlanması: düzəlişlər və tapılan çatışmazlıqlar

Hər sətir: nə yazılmışdı → kodda nə var → qərar.

1. **Ofis saatları artıq var; yeni cədvəl açılmır.** `decisions.md` §6 `office_slots` və `office_bookings` yaradır,
   `office_bookings` isə mövcuddur (`0340:7`). Var: həftəlik aralıq, slot 10–60 dəq, otaq və ya `https` keçid
   (`qa/domain.py:64–79`), 14 gün irəli, bir müəllimlə ən çox 2 açıq rezerv, ikiqat rezervi baza rədd edir
   (`0340:10`), hər iki tərəf ləğv edir, 2 saat qalmış bir xatırlatma, iCal. Çatmır: tutum, birdəfəlik tarix, bir
   günün bağlanması, müəllimin ləğv səbəbi, 24 s + 1 s xatırlatma, S1 əhatəsi (`qa/repo.py:188` qrupu və
   `begin_date`-i yoxlamır), dekanlıq statistikası. Qərar: `modules/qa/office_hours.py` yerində genişlənir (OH-01..05).
2. **`message` növü tutulub.** `comms/domain.py:22`: `"message": «Dekanlıqdan mesajlar»` (müraciət yazışması,
   `r_services.py:449`). Qərar: üç yeni növ: `dm` «Şəxsi mesajlar», `channel` «Sinif söhbətləri», `moderation` «Mesaj
   şikayətləri». `dm` və `channel` `EMAIL_OFF`-a düşür; heç biri `PUSH_BODY` və `PUSH_TITLE`-də deyil, yəni push-un
   başlığı növün adıdır, mətni boşdur (`comms/service.py:469–471`): SA-28 kodun özü ilə təmin olunur.
3. **Sinif elanı ilə kanal təkrarlanırdı.** Qərar 5 kanalı defolt «yalnız elan» edir; bu, mövcud sinif elanının
   (`class_posts`, `0503`) eynisidir. Qərar: kanal «Sinif söhbəti»dir və defolt **yoxdur**. Müəllim onu öz sinif
   kartı üçün açır («Sinif söhbətini aç»). Açıq söhbətdə tələbələr yazır; müəllim dayandırır (`paused`: yalnız
   müəllim yazır) və ya arxivləyir. Rəsmi elan `classwork`-da qalır. Səbəb: Classroom və Teams-də sinif axınında
   tələbə yazır, müəllim məhdudlaşdırır; moderasiya yükünü müəllim özü seçir.
4. **429 izlənmir.** Qərar 20 «429 + audit `refused`» deyir; `legacy/common.py:380` 401 və 429-u izdən çıxarır.
   Qərar: limit aşanda 429, audit yoxdur (limitin özü DB-dədir). `/api/messaging/` `TRACED_WRITES`-a əlavə olunur:
   403 və 404 imtinalar izlənir (əhatədən kənar id-yə yazı cəhdi).
5. **Oxunuş və yazı əhatəsi fərqlidir.** §4 «hər oxunuşda canlı» deyir, qərar 2 «qeydiyyat bitəndən sonra söhbət
   oxunur». Qərar: 1:1-də oxumaq üzvlüklədir, yazmaq canlı əhatə ilə (`can_write`, `why`). Kanalda hər ikisi canlıdır.
6. **Silinən mesajın sübutu.** Qərar 9 silinən mesajın mətnini dərhal silir; göndərib silən təhqirçi şikayətdən
   qurtulur. Qərar: silinən mesaj hamıya «silinib» görünür, mətn 30 gün serverdə qalır və heç bir marşrutla
   verilmir; bu müddətdə qarşı tərəf onu şikayət edə bilir (surət şikayətə düşür). 30 gündən sonra `messaging.purge`
   mətni və faylı silir. Məxfilik sənədində yazılır.
7. **Axtarış: FTS5 yox, öz termin indeksi.** Kodda FTS5 yoxdur; hər Python qurulmasında olması zəmanətli deyil.
   Qərar: `message_terms(conversation_id, term, message_id)` (`WITHOUT ROWID`), terminlər `engine.tokens` + `stem`
   (`legacy/engine.py:56`, `:60`) ilə. Axtarış yalnız çağıranın söhbət id-ləri üzrədir.
8. **Markdown.** `core.js:465` `md()` başlıq, sitat düyməsi (`[1]`, `:462`) verir, keçid vermir. Qərar: yeni
   `mdLite()` (qalın, kursiv, kod, siyahı, `https://` avtokeçid `rel="noopener noreferrer nofollow"`). Server yalnız
   xam mətn saxlayır; HTML heç vaxt saxlanmır.
9. **Bildirişin yığılması bildiriş cədvəlini oxumur.** Qərar 14 üçün `notified_id` göstəricisi üzv sətrindədir:
   `last_read_id >= notified_id` olanda yeni bildiriş yazılır. Söhbət oxunanda `comms.withdraw`
   (`comms/service.py:737`) həmin keçidin bildirişini və göndərilməmiş push-unu götürür.
10. **Nişan üçün ayrıca sorğu yoxdur.** `shell.js:132` hər 30 s `/api/badges` çağırır (`r_core.py:154`). Qərar 25-in
    `GET .../unread`-i əvəzinə `badges`-ə `messages` (və moderatora `reports`) açarı əlavə olunur.
11. **Fayl cədvəli paylaşılır.** `files.purpose` (`0500:10`); `classwork.files` işi yalnız `submission` və
    `material` yetimlərini silir (`classwork/service.py:1938`, `repo.py:409`), blob isə heç bir sətir adlandırmayanda
    silinir (`repo.py:421`). Qərar: mesaj faylı `purpose='message'` sətridir, `/api/files` onu vermir
    (`r_core.py:306`); yetimləri `messaging.files` işi silir. Hədd hamıya 25 MB (`filecheck.py:27`), ayrıca gündəlik
    kvota.
12. **Ləğv üçün sərt 2 saat həddi yoxdur.** Qərar 15 tələbəyə 2 saatdan gec ləğvi qadağan edir; nəticə gəlməməkdir.
    Qərar: tələbə görüş başlayana qədər ləğv edir; 2 saatdan gec ləğv müəllimdə «son anda ləğv» kimi görünür.
13. **Heyət söhbəti.** Qərar 4 qalır: dekanlıq ↔ öz fakültəsinin müəllimi və kafedra müdiri; kafedra müdiri ↔ öz
    kafedrasının müəllimi; müəllim ↔ eyni fənnin müəllimi. Akademik ofisin gələn qutusu yoxdur (yalnız növbə):
    moderator öz yazışmasını qiymətləndirməsin.
14. **Moderasiya icazəsi.** Yeni `perm` `messaging.moderate`: `("academic_office",)` (`core/perms.py:17`). Fakültə
    əhatəli akademik ofis yalnız tərəflərindən biri öz fakültəsinin tələbəsi olan şikayəti görür
    (`legacy/common.py:439` `covers`); heyət↔heyət şikayəti yalnız universitet-geniş ofisə.
15. **Sanksiya.** «Susdurma 7/30 gün» yalnız tələbəyə tətbiq olunur (mesajlaşmada yazmaq olmur, oxumaq olur).
    Müəllimə qarşı nəticə: əsassız, xəbərdarlıq və ya insident (əmək münasibəti moderatorun işi deyil).
16. **Universitet ayarı.** `tenant.messaging`: `enabled` (insident açarı, SA-60 kimi), `student_dm` (tələbə söhbət
    başlada bilər; defolt açıq), `read_receipts` (defolt açıq), `edit_minutes` (15; 0–60). Saxlama
    `RETENTION["messaging_days"]` = `("messaging_keep_days", 730, 90, 3650)`.

## 2. Hədəf axın, ekran-ekran

**2.1 Gələn qutusu `/messages`** (tələbə, müəllim, kafedra müdiri, dekanlıq). Sol sütun: axtarış, «Yeni mesaj»,
söhbətlər (ad, son mesajın vaxtı, oxunmamış say, susdurulmuş işarəsi), altında «Sinif söhbətləri». 30 söhbət,
«daha köhnələr». Sağda açıq söhbət. 390 px: yalnız siyahı; söhbət tam ekran, «geri» düyməsi.

**2.2 Yeni mesaj.** Modal: ad üzrə axtarış. Tələbə yalnız onu bu gün öyrədən müəllimləri görür (fənn adı ilə).
Müəllim öz bölmələrinin tələbələrini (qrup ilə) və eyni fənnin müəllimlərini; kafedra müdiri və dekanlıq öz
əhatəsindəki heyəti. Tələbə tələbəni heç vaxt görmür. Mövcud cüt üçün köhnə söhbət açılır.

**2.3 Söhbət `/messages/:id`.** Başlıq: qarşı tərəf, fənn, «Qəbula yazıl» (müəllimin qəbul saatı varsa), susdur.
Mesajlar aşağıdan; yeni mesaj 5 s sorğu ilə gəlir (2 dəq hərəkətsizlikdən sonra 15 s, gizli tabda dayanır). Öz
mesajında 15 dəq «redaktə», həmişə «sil»; başqasının mesajında «şikayət et». 1:1-də son oxunmuş öz mesajının altında
«oxundu». Yazı sahəsi: mətn (4000), 5 fayl, `Enter` göndərir, `Shift+Enter` sətir. Yazmaq olmursa sahənin yerində
səbəb: «Bu müəllim sizi artıq öyrətmir», «Mesajlaşma müvəqqəti bağlıdır», «Yazmaq hüququnuz {tarix} tarixinədək
məhdudlaşdırılıb», «Cavab gözlənilir: ardıcıl 5 mesaj yazmısınız».

**2.4 Sinif söhbəti.** Müəllim «Siniflərim» kartında və ya gələn qutusunda «Sinif söhbətini aç» (hədəf: öz
bölməsinin qrup/yarımqrupu; bir neçə qrup seçilə bilər). Üzvlər canlıdır. Tələbə yazır, `@ad` ilə üzvü qeyd edir.
Müəllim: mesajı gizlət, tələbəni 7 günə susdur, söhbəti dayandır/aç, arxivlə, üzv siyahısı. Oxundu qəbzi yoxdur.

**2.5 Şikayət.** «Şikayət et» → səbəb (təhqir, spam, təhdid, uyğunsuz, digər) + qeyd. Cavab: «Şikayətiniz
göndərildi». Şikayətçi nəticəni «baxıldı» bildirişi ilə görür.

**2.6 Moderasiya növbəsi `/staff/messages/reports`** (akademik ofis). Siyahı mətnsizdir: tarix, səbəb, növ (1:1 və
ya kanal), vəziyyət. «Aç» → məcburi səbəb (≥10 simvol) → şikayət olunan mesaj və ətrafındakı ən çox 5+5 mesajın
dondurulmuş surəti. Qərar: əsassız, xəbərdarlıq, məhdudiyyət 7/30 gün (yalnız tələbə), insident (ikinci amil).
Söhbətin qalanı açılmır.

**2.7 Qəbul saatları `/office-hours`** (mövcud ekran genişlənir). Müəllim: həftəlik aralıq və ya birdəfəlik tarix,
tutum 1–10, «bu günü bağla» (səbəblə, rezervlər ləğv olunur). Tələbə: yalnız onu öyrədən müəllimlər, boş yerlər,
«mesaj yaz» keçidi. Dekanlıq və kafedra müdiri `/staff/office-hours`: müəllim üzrə həftəlik saat, son 30 günün slot
sayı və doluluq faizi; ad, mövzu və kimin gəldiyi yoxdur.

**2.8 Ayarlar.** Bildiriş ayarlarında üç yeni növ (mövcud ekran, `comms.KINDS`-dən özü gəlir). Universitet
ayarlarında «Mesajlaşma» bölməsi (§1.16) və saxlama müddəti; administrator yalnız sayları görür.

## 3. Model (miqrasiyalar 0520–0522)

**0520_messaging.sql**
- `conversations(id, kind 'direct'|'channel', a_id, b_id, course_id, opened_by, state 'open'|'paused'|'archived',
  last_id, last_at, created_at)`; `UNIQUE(a_id, b_id) WHERE kind='direct'` (`a_id < b_id`); indeks `(course_id) WHERE kind='channel'`.
- `conversation_targets(conversation_id, course_id, group_id, subgroup)`; `UNIQUE(course_id, group_id,
  IFNULL(subgroup, 0))` (bir sinif bir söhbətdədir; `group_id = 0`: bütün fənn).
- `conversation_members(conversation_id, user_id, last_read_id, unread, notified_id, muted, last_at,
  PRIMARY KEY(conversation_id, user_id))`; indekslər `(user_id, last_at DESC)` və `(user_id) WHERE unread > 0 AND muted = 0`.
- `channel_reads(conversation_id, user_id, last_read_id, notified_id, muted, silenced_until, silenced_by,
  PRIMARY KEY(conversation_id, user_id))`; indeks `(user_id)`.
- `messages(id, conversation_id, author_id, text, mentions, files, created_at, edited_at, deleted_at, hidden_at,
  hidden_by)`; indekslər `(conversation_id, id)`, `(author_id, id)`, `(created_at)`.
- `message_files(message_id, file_id, position)`; indeks `(file_id)`. Fayl sətri `files`-dədir (`purpose='message'`).
- `message_terms(conversation_id, term, message_id, PRIMARY KEY(conversation_id, term, message_id)) WITHOUT ROWID`.

**0521_messaging_moderation.sql**
- `message_reports(id, message_id, conversation_id, reporter_id, author_id, reason, note, snapshot, status
  'open'|'reviewing'|'closed', opened_by, opened_at, open_reason, outcome, decided_by, decided_at, decision_note,
  hold_until, created_at)`; `UNIQUE(message_id, reporter_id)`, indeks `(status, created_at)`. Trigger: `closed`
  sətrin qərar sahələri dəyişmir (yalnız `snapshot`-ın boşaldılması).
- `messaging_restrictions(id, user_id, until, report_id, set_by, created_at)`; indeks `(user_id, until)`.

**0522_office_hours_plus.sql**
- `office_hours`: `capacity INTEGER NOT NULL DEFAULT 1`, `day TEXT` (birdəfəlik tarix; NULL: həftəlik).
- `office_closures(teacher_id, day, reason, created_at, PRIMARY KEY(teacher_id, day))`.
- `office_bookings`: `cancel_reason TEXT`; `idx_office_bookings_slot` silinir, yerinə `UNIQUE(teacher_id, day, start,
  student_id) WHERE status='booked'`; tutum yazı kilidi altında yoxlanır (`qa/office_hours.py:75` artıq kilidləyir).

Üzvlük qaydası (bir yerdə, `messaging/service.py`):
- 1:1 yazı: `classwork.service` keçidləri ilə canlı əhatə: müəllim → `scopes()` + tələbənin bugünkü qeydiyyatı
  (`covers`); tələbə → fənnin müəllimlərindən əhatəsi onu örtənlər. Heyət: `domain.staff_pair(a, b)` (rol, fakültə,
  kafedra, ortaq fənn faktları ilə; I/O-suz).
- Kanal: tələbə fənnin bugünkü auditoriyasındadır və hədəfə düşür (`classwork.domain.in_targets`); müəllim fənnin
  müəllimidir və əhatəsi hədəflərdən birini örtür.
- Əhatədən kənar və mövcud olmayan id eyni 404-dür (bayt-bayt).

## 4. Qurma tapşırıqları

Prioritet: P0 = onsuz proqram təhvil verilmir; P1 = tam nəticə üçün lazımdır, amma başqa tapşırığı bloklamır. Hamısı qurulur.

### Paket B1: nüvə (model, söhbət, mesaj, fayl, axtarış)

| Id | P | İş | Fayllar | Qəbul meyarı (test sübut edir) |
|---|---|---|---|---|
| MSG-01 | P0 | Miqrasiya 0520, modul skeleti, `legacy/routes.py`-də import | `backend/migrations/0520_messaging.sql`, `modules/messaging/{__init__,domain,service,repo,routes}.py` | `manage.py migrate` təmiz bazada və `9aee4f5` bazasında keçir; `test_layers.py` yaşıldır (domain I/O-suz, SQL yalnız `repo.py`) |
| MSG-02 | P0 | Əhatə keçidləri: `classwork.service.teachers_of(c, student)`, `students_of_teacher(c, user, q, limit)`, `teaches(c, teacher, student_id)`, `course_students(c, course_id, student_id=None)`, `check_name`/`check_file` (filecheck), `keep_upload(..., purpose=None)` | `modules/classwork/service.py` (yalnız əlavə) | Vahid test: başqa qrupun seminar müəllimi tələbəni «öyrətmir»; `begin_date` sabah olan qeydiyyat sayılmır; `end_date` keçmiş sayılmır; mövcud classwork testləri dəyişmədən keçir |
| MSG-03 | P0 | 1:1: `GET /people`, `POST /conversations` (aç və ya tap), `GET /conversations`, `GET /conversations/{id}`; `domain.staff_pair` | `messaging/*` | `test_messaging_direct.py`: tələbə→öz müəllimi 201, eyni cüt ikinci dəfə 200 və eyni id; tələbə→tələbə 404; tələbə→başqa fənnin müəllimi 404; müəllim→əhatəsindən kənar tələbə 404; dekanlıq→başqa fakültənin müəllimi 404; admin və leader bütün marşrutlarda 403; `student_dm=false` olanda tələbə başlada bilmir, cavab verə bilir |
| MSG-04 | P0 | Mesaj: göndər, siyahı (`after`/`before`, 30), redaktə (pəncərə), sil (yumşaq, §1.6), `POST /read`, `PUT /mute`, oxundu qəbzi | `messaging/*` | Qeydiyyat bitəndən sonra oxu 200, yazı 403 `why=not_taught`; 16-cı dəqiqədə redaktə 403; silinmiş mesajın mətni heç bir cavabda yoxdur, bazada 30 gün var; qarşı tərəf oxuyanda müəllif `read_up_to` görür, `read_receipts=false` olanda görmür; boş, 4001 simvollu, idarəedici simvollu mətn tərcüməli 400 |
| MSG-05 | P0 | Sinif söhbəti: `GET /channels/options`, `POST /channels`, `PUT /conversations/{id}/state`, üzv siyahısı, mention | `messaging/*`, `0520` | Müəllim yalnız öz bölməsinin qrupu üçün açır (başqa qrup 404); eyni qrup üçün ikinci söhbət 409; hədəfdən kənar tələbə 404; `paused`-də tələbə yazısı 403, müəllim yazır; `archived`-də heç kim yazmır; qeydiyyatı bitən tələbə növbəti sorğuda 404 alır; üzv olmayanın `@` qeydi 400; kanal cavabında oxundu məlumatı yoxdur |
| MSG-06 | P0 | Fayl: `POST /api/messaging/files` (`Upload`, `filecheck`, kvota `msg_upload_mb` 100 MB/gün), `GET /api/messaging/files/{id}` (üzv yoxlaması, `attachment`, `sandbox` CSP, «yoxlanılmayıb»), iş `messaging.files` (24 s yetimlər) | `messaging/*` | `.exe` və ad-məzmun uyğunsuzluğu 400; 6-cı fayl 400; üzv olmayan 404; `/api/files/{id}` və `/api/classwork/files/{id}` mesaj faylını başqasına vermir; `classwork.files` və `classwork.purge_old` mesaj faylını silmir; qoşulmamış fayl 24 saatdan sonra silinir, blob başqa sətir adlandırırsa qalır |
| MSG-07 | P1 | Axtarış `GET /search?q=` (termin indeksi; redaktə, silmə, gizlətmədə yenilənir) | `messaging/*` | Başqasının söhbətindəki söz nəticədə yoxdur; «imtahan» sorğusu «imtahanda»nı tapır; silinmiş və gizlədilmiş mesaj tapılmır; kanaldan çıxan tələbə onun mesajlarını tapmır; plan testində `messages` skanı yoxdur |
| MSG-08 | P0 | Limitlər: `msg_send` 30/dəq, `msg_day` 600/gün, `msg_start` 20/saat, `msg_report` 10/saat; tələbənin cavabsız 1:1-də ardıcıl 5 mesajı; eyni mətn ardıcıl 3 dəfədən çox | `core/security.py`, `messaging/domain.py` | 31-ci mesaj 429; 6-cı ardıcıl cavabsız mesaj 403 `why=wait_reply`, müəllim cavab verəndən sonra keçir; 4-cü eyni mətn 400; limitlər iki işçi prosesdə ortaqdır (`rate_hits`) |
| MSG-09 | P0 | Nişan və matris: `badges.messages` (1:1: qismən indeks; kanal: `last_id` > `last_read_id`), `TRACED_WRITES`, `tests/security/matrix.json`, `perms.messaging.moderate` | `legacy/r_core.py`, `legacy/common.py`, `core/perms.py`, `tests/security/matrix.json` | `test_authz_matrix.py` yaşıldır; `badges` üçün sorğu sayı söhbətlərin sayından asılı deyil (5 və 500 söhbətdə eyni say, `store.take` izi ilə); susdurulmuş söhbət nişana düşmür; 403/404 yazı imtinası audit `refused` verir (`traced()`), 429 vermir |

### Paket B2: bildiriş, moderasiya, məxfilik

| Id | P | İş | Fayllar | Qəbul meyarı |
|---|---|---|---|---|
| MSG-10 | P0 | Növlər `dm`, `channel`, `moderation` (`KINDS`, `EMAIL_OFF`); mesajda bildiriş (`email=False`), yığılma (`notified_id`), oxuyanda `comms.withdraw`; kanalda `notify_many`; mention susdurulmuşa da tətbiqdaxili | `comms/domain.py`, `comms/service.py` (keçid `email_wanted`), `messaging/service.py` | Oxunmamış söhbətə 40 mesaj = 1 bildiriş sətri və 1 push sətri; oxuyandan sonrakı mesaj yenisini yaradır; `push_outbox` yükündə mesajın mətni və göndərənin adı yoxdur (az/en/ru üçün yoxlanır); susdurulmuş söhbət bildiriş vermir, mention verir; 300 nəfərlik kanalda yazı `ZEKA_TX_GUARD`-ı keçmir |
| MSG-11 | P1 | Gündəlik e-poçt xülasəsi: iş `messaging.digest` (saatda bir, şəxsə gündə bir dəfə, yerli 08:00-dan), yalnız `dm` üçün e-poçtu açan şəxsə, yalnız saylar və söhbət adları | `messaging/service.py`, `legacy/periodic.py` (import) | E-poçt defolt getmir; açan şəxsə gündə bir məktub; məktubda mesaj mətni yoxdur; oxunmamış yoxdursa məktub yoxdur; iş iki dəfə işləyəndə ikinci məktub yoxdur |
| MSG-12 | P0 | Şikayət: miqrasiya 0521, `POST /messages/{id}/report` (surət: mesaj + 5 əvvəl + 5 sonra), silinmiş mesajın 30 gün ərzində şikayəti, təkrar şikayət idempotent | `0521_messaging_moderation.sql`, `messaging/*` | Üzv olmayan 404; öz mesajına şikayət 400; surət şikayət anındakı mətni saxlayır (sonrakı redaktə və silmə onu dəyişmir); 11-ci şikayət 429; moderatorlara bir `moderation` bildirişi |
| MSG-13 | P0 | Növbə: `GET /reports` (mətnsiz), `POST /reports/{id}/open` (səbəb ≥10, audit `messaging_review`), `POST /reports/{id}/decide`, `POST /reports/{id}/incident` (`stepup=True`), məhdudiyyət, qərar bildirişi | `messaging/*`, `matrix.json` | Siyahı cavabında `snapshot` və mesaj mətni yoxdur; səbəbsiz açma 400 və audit yoxdur; hər açma bir audit sətridir (kim, şikayət, səbəb); moderator söhbətin başqa mesajını heç bir marşrutla ala bilmir (parametrli test: bütün `/api/messaging/` GET-ləri 403/404); fakültə əhatəli ofis başqa fakültənin şikayətini 404 alır; öz mesajına şikayəti olan moderator onu 404 alır; bağlanmış şikayət ikinci qərarı 409 ilə rədd edir; məhdudlaşdırılan tələbə yazanda 403 `why=restricted`, oxuyur; müəllimə məhdudiyyət 400; şikayətçiyə «baxıldı», müəllifə yalnız tədbir olanda; prod-da insident ikinci amilsiz 403 |
| MSG-14 | P0 | Müəllim moderasiyası: `POST /messages/{id}/hide`, `POST /conversations/{id}/silence` (0 və ya 7 gün) | `messaging/*` | Yalnız kanalın müəllimi; 1:1-də 404; gizlədilən mesaj üzvlərə «müəllim gizlətdi», müəllifə öz mətni ilə görünür; susdurulan tələbə yazanda 403, oxuyur; müəllim başqa müəllimin mesajını gizlədə bilmir |
| MSG-15 | P0 | Saxlama və məxfilik: `RETENTION["messaging_days"]`, `messaging.purge` (`retention_purge`-dən: köhnə mesaj, fayl baytı, terminlər; silinmiş mesajın mətni 30 gündən sonra; bağlanmış şikayətin surəti 30 gün, insident 365 gün sonra), `INVENTORY` + `VIA`, `docs/privacy/data-inventory.md` | `identity/privacy.py`, `identity/repo.py`, `legacy/periodic.py`, `messaging/*`, `docs/privacy/data-inventory.md` | `test_privacy.py` yaşıldır; ixracda öz 1:1 söhbətləri tam, kanaldan yalnız öz mesajları, öz şikayətləri (surətsiz) var; silmədən sonra mesajlar qalır və müəllif `#id` görünür, `conversation_members`, `channel_reads`, məhdudiyyət sətirləri silinir; açıq şikayətin surəti saxlama müddətindən sonra da qalır; `purge` partiyalarla işləyir (yazı kilidi qısa) |
| MSG-16 | P1 | `tenant.messaging` (§1.16): admin marşrutu ilə, audit köhnə və yeni dəyərlə; `enabled=false` olanda yazı 503, oxu işləyir; adminə saylar (`GET /api/admin/messaging`) | `modules/tenant/service.py`, `messaging/*` | Açar bağlananda bütün yazı marşrutları 503 və tərcüməli mətn; hər işçi prosesdə dərhal; admin cavabında yalnız saylar var, mətn və ad yoxdur |

### Paket B3: qəbul saatları (mövcud modulun genişlənməsi)

| Id | P | İş | Fayllar | Qəbul meyarı |
|---|---|---|---|---|
| OH-01 | P0 | Miqrasiya 0522; tutum; birdəfəlik tarix | `0522_office_hours_plus.sql`, `qa/{domain,office_hours,repo}.py` | Tutumu 3 olan slotu 3 tələbə götürür, 4-cü 409; eyni tələbə eyni slotu iki dəfə götürə bilmir; iki paralel sorğu tutumu aşmır; birdəfəlik tarix yalnız o gün slot verir; köhnə rezervlər miqrasiyadan sonra qalır |
| OH-02 | P0 | S1 əhatəsi: müəllim siyahısı `classwork.service.teachers_of` ilə | `qa/office_hours.py`, `qa/repo.py` | Başqa qrupun müəllimi siyahıda yoxdur və ona rezerv 404; `begin_date` gələcək olan qeydiyyat sayılmır; köhnə testlər yenilənir |
| OH-03 | P0 | Günü bağlama (`POST /api/office-hours/close {day, reason}`), müəllimin ləğvində məcburi səbəb, tələbə ləğvi başlanğıca qədər, «son anda ləğv» işarəsi | `qa/*` | Bağlanan günün rezervləri ləğv olunur və hər tələbə səbəbi görür; bağlı gün boş yer vermir; səbəbsiz müəllim ləğvi 400; başlamış görüş ləğv olunmur |
| OH-04 | P1 | Xatırlatma 24 s və 1 s (`reminders_sent` pillələri `day`, `hour`), 1 s pilləsi sakit saata düşürsə sakit saatdan əvvələ çəkilir, ləğv olunmuş rezervə getmir | `qa/office_hours.py`, `legacy/periodic.py` | Hər pillə hər tərəfə bir dəfə; ləğvdən sonra heç biri; 08:30 görüşünün 1 s pilləsi əvvəlki axşam 22:00-dan əvvəl gedir; push-da ad və mövzu yoxdur |
| OH-05 | P1 | Dekanlıq və kafedra statistikası `GET /api/office-hours/stats` (əhatə ilə), ekran `/staff/office-hours`; ekran `qa.js`-dən `office-hours.js`-ə köçür, «mesaj yaz» keçidi | `qa/*`, `frontend/js/office-hours.js`, `frontend/js/qa.js`, `shell.js` | Cavabda tələbə adı, mövzu, rezerv id-si yoxdur; başqa fakültənin müəllimi yoxdur; köhnə `/office-hours` marşrutu işləyir |

### Paket B4: ekranlar

| Id | P | İş | Fayllar | Qəbul meyarı (brauzer) |
|---|---|---|---|---|
| UI-01 | P0 | `mdLite()` | `frontend/js/core.js` | Node yoxlaması: `<script>`, `javascript:`, `onerror`, `[x](http://…)` zərərsiz mətn kimi çıxır; `https://` keçidi `rel` və `target` ilə |
| UI-02 | P0 | Gələn qutusu, söhbət, yeni mesaj, fayl, redaktə/sil, şikayət, susdur, axtarış, sorğu ritmi | `frontend/js/inbox.js`, `frontend/css/m-messaging.css`, `frontend/index.html`, `frontend/js/main.js` | e2e `tests/e2e/messaging.js`: tələbə yazır, müəllim 10 s içində görür və cavab verir, tələbədə «oxundu»; 390 px-də üfüqi sürüşmə yoxdur; gizli tabda sorğu getmir |
| UI-03 | P0 | Sinif söhbəti: açma, mention seçicisi, müəllim alətləri; «Siniflərim» kartından keçid | `inbox.js`, `frontend/js/classes.js` (yalnız keçid) | e2e: müəllim açır, tələbə yazır, müəllim gizlədir, tələbədə «müəllim gizlətdi» |
| UI-04 | P0 | NAV və BOTTOM «Mesajlar» (tələbə, müəllim, kafedra müdiri, dekanlıq), nişan `messages`; akademik ofisə «Mesaj şikayətləri» (nişan `reports`); dekanlıq və kafedraya «Qəbul saatları icmalı» | `frontend/js/shell.js` | Hər rolun menyusunda giriş var; leader və adminin menyusunda yoxdur; yeni mesajdan sonra nişan 30 s içində artır |
| UI-05 | P0 | Moderasiya ekranı | `frontend/js/inbox.js` və ya `staff.js` | e2e: səbəbsiz «Aç» bağlıdır; qərardan sonra şikayət siyahıdan çıxır |
| UI-06 | P0 | Qəbul saatları ekranının yeni sahələri (OH-01..05) | `frontend/js/office-hours.js` | e2e: müəllim tutumlu aralıq yaradır, tələbə götürür, müəllim günü bağlayır, tələbə səbəbi görür |
| UI-07 | P0 | i18n və a11y: `i18n/en|ru/messaging-*.json`; `SCREENS`: `inbox`, `inbox-conversation`, `inbox-new`, `class-channel`, `message-reports`, `message-report`, `office-hours-teacher`, `office-hours-student`, `office-hours-stats` | `i18n/*`, `tests/integration/test_a11y.py`, `tests/e2e/a11y.js` | `tools/i18n.py stats` 100%, `lint` 72-dən artıq deyil; axe 1280 və 390 px, açıq və tünd: pozuntu yoxdur; mesaj siyahısı `role="log"` və `aria-live="polite"`, sürüşən bölgə adlıdır və fokus alır |

### Paket B5: miqyas, demo, sənəd, yekun

| Id | P | İş | Fayllar | Qəbul meyarı |
|---|---|---|---|---|
| SC-01 | P0 | Sorğu planları: siyahı, nişan, mesaj səhifəsi, axtarış, növbə, statistikalar | `tests/load/test_query_plans.py`, `tools/queryplan.py` | 1 000 sətirdən böyük cədvəldə tam skan yoxdur (university dataset + 200 000 mesaj) |
| SC-02 | P0 | Yük ssenarisi `chat`: 300 istifadəçi, 5 s sorğu, 20 s-də bir mesaj | `tools/loadtest.py`, `docs/perf/messaging.md` | 300 s, bir proses: 5xx 0, 503 0, itmiş mesaj 0; p95 sənəddə yazılır; `read` ssenarisi əvvəlki bazadan 10%-dən çox düşmür |
| SC-03 | P1 | Demo: `content/messaging.json`, `messaging.service.seed_demo`, `store.seed_messaging` (`seed_classwork`-dən sonra, `store.py:1244`, `:1314`) | `content/messaging.json`, `legacy/store.py`, `messaging/service.py` | `run.py --reset` iki dəfə eyni sətirləri verir; demo tələbədə 2 söhbət və 1 sinif söhbəti, demo müəllimdə 1 oxunmamış; bildiriş və push yaranmır; mövcud testlər (sayğaclar) yaşıldır |
| SC-04 | P0 | Sənəd: `CLAUDE.md` («Things that will bite you»: Messaging), `docs/CODEMAP.md`, `docs/DEMO.md`, `SPEC.md` xəritəsi, `docs/runbooks/messaging-moderation.md`, `docs/handover.md` | sənədlər | Sənədlərdə marşrut, cədvəl və iş adları koddakı ilə eynidir (əl ilə yoxlama) |
| SC-05 | P0 | Yekun: tam dəst bir dəfə, brauzer gəzintisi az/en/ru, 1440 və 390 px | `docs/plans/messaging/acceptance.md` | §5-in bütün əmrləri yaşıl; gəzintinin hər addımı sənəddə nəticə ilə |

## 5. Yoxlama

```bash
python backend/manage.py migrate && python backend/run.py --reset --port 5520
ruff check . && mypy
for f in frontend/js/*.js; do node --check "$f"; done
python tools/i18n.py lint && python tools/i18n.py extract && python tools/i18n.py build && python tools/i18n.py stats
python tests/security/test_authz_matrix.py            # matrisin fərqi gözlə oxunur
python -m pytest tests/unit/test_messaging_domain.py tests/integration/test_messaging_*.py tests/integration/test_office_hours.py \
  tests/security/test_messaging_authz.py tests/integration/test_privacy.py tests/unit/test_layers.py tests/load -q
python tools/queryplan.py --dataset university
python tools/loadtest.py --scenario chat --users 300 --seconds 300 --dataset faculty --fail-on-errors
python -m pytest -q                                   # tam dəst, hər paketin sonunda bir dəfə
```

Təhlükəsizlik baxışı (B2-dən sonra, ayrıca agent təkzib etməyə çalışır): əhatədən kənar id-nin bayt-bayt 404-ü;
moderatorun surətdən kənar oxuya bilməməsi; push və e-poçt yükü; fayl marşrutları; XSS (`mdLite`, fayl adı, ad);
limitlərin iki prosesdə ortaqlığı; imtahan sessiyasının mesaj marşrutlarına çatmaması.

## 6. Paketlər və ardıcıllıq

B1 → B2 → B3 → B4 → B5. B3-ün faylları (`modules/qa`, `0522`) B1 və B2-dən ayrıdır; ortaq olanlar: `matrix.json`,
`legacy/periodic.py`, `identity/repo.py`. Buna görə paketlər ardıcıl gedir, hər biri öz commit-i və push-u ilə.

## 7. Bu proqramda edilmir (və səbəbi)

- Tələbə↔tələbə şəxsi mesaj (qərar 3), websocket və long-poll (qərar 25), reaksiya, yazır göstəricisi, zəng.
- Akademik ofisin və rəhbərliyin gələn qutusu (§1.13).
- Görüşə gəlib-gəlməmə qeydi və kurator rolu: modeldə yoxdur, sahibin qərarı lazımdır.
- Forum, tutor sualları, tapşırıq şərhləri, klub mesajları dəyişmir (qərar 29).

## 8. Qurma qeydləri (B1, 2026-12-21)

- Mesaj cədvəli `conversation_messages` adlanır: `messages` adı AI söhbətlərinindir (`0001_baseline.sql:21`). Planın
  `messages` dediyi hər yer bu cədvəldir.
- `tenant.messaging` bölməsi (`core/tenant.py`, §1.16) B1-də oxunur: `enabled` (yazı 503), `student_dm`, `read_receipts`,
  `edit_minutes`. Admin ekranı və audit qeydi MSG-16-da (B2).
- `INVENTORY`-yə B1-in cədvəlləri dərhal yazıldı (`test_privacy.py` yeni sütunu tələb edir): öz mesajları ixracda
  silinmiş mətnsiz və `first_text`-siz (`SELECTS`). Tam 1:1 ixracı, kanalda silmə və saxlama B2-dədir (MSG-15).
- Kanalın «semestri bitib» şərti: fənnin termininin `exam_end` günü keçib (`academic_terms`).
- Söhbətin `rev` sütunu: redaktə, silmə, vəziyyət dəyişəndə artır; sorğu (`?after=`) onu qaytarır, ekran səhifəni
  yenidən oxuyur.

## 9. Qurma qeydləri (B2, 2026-12-21)

- Sinif söhbətinin bildirişi sorğuda yazılmır: göndərmə bir `channel_notices` sətri yazır (üzv sayından asılı deyil,
  MSA-22), iş `messaging.notify` (30 s) üzvləri canlı hesablayır və hər birinə oxuyana qədər bir bildiriş yazır
  (`channel_reads.notified_id`). `notify_fanout` istifadə olunmur: oxuyanın `comms.withdraw_own`-u başqasının fan-out-una
  toxunmur (MSA-21). 1:1-də bildiriş sorğunun özündədir (bir sətir, `conversation_members.notified_id`).
- Qeyd (mention) susdurulmuş sinif söhbətində yalnız müəllim yazanda bildiriş verir (MSA-23 qərar 11-i əvəz edir).
- Moderatorun «tərəf» olması şikayət anında `message_reports.parties`-də donur (şikayətçi, müəllif, 1:1-in iki üzvü,
  kanalın o anki müəllimləri, surətdəki müəlliflər); fakültə əhatəsi `faculties`-dədir (tələbə tərəflərin fakültəsi).
- Şikayəti açan moderator qərarı da verir: başqa moderator `reviewing` şikayətə 409 alır.
- İnsidentin «surətdən kənar» oxunuşu `manage.py messaging-extract`-dır (veb marşrutu yoxdur); runbook:
  `docs/runbooks/messaging-moderation.md`.
- Qəza açarı yalnız mesaj yazılarını dayandırır; şikayət, moderasiya, oxu işarəsi və susdurma işləyir (sübut və təhlükəsizlik
  hərəkətləri açar söndürüləndə daha çox lazımdır).
- Silmədə sinif söhbətindəki mesajlar `messaging.erase` ilə «silinib» olur (privacy.decide-dən, eyni tranzaksiyada); fayl
  bağlantısı dərhal, fayl və bloku `messaging.files` işində (24 saatdan köhnə yükləmə: növbəti saatda) silinir.
- Admin ekranında «Mesajlaşma» kartı (açarlar və cəmlər) və saxlama müddəti sahəsi B2-də əlavə olundu: `retention`
  bölməsi bütün açarları tələb edir, sahəsiz ekran saxlaya bilməzdi.

## 10. Qurma qeydləri (B3, 2026-12-21)

- `0522` planın sütunlarına `office_hours.ended_at`-ı əlavə edir: statistika son 30 günün slotlarını aralığın yarandığı
  gündən bitdiyi günə qədər sayır (bitmiş aralıq da). Köhnə `idx_office_bookings_slot` silinir, yerinə
  `idx_office_bookings_seat (teacher_id, day, start, student_id) WHERE status='booked'`; tutum yazı kilidi altında yoxlanır.
- Bir müəllim bir tarixdə ən çox 60 yer təklif edir (`domain.MAX_SEATS_DAY`, `busiest_day`): günü bağlama və aralığı
  bitirmə bir sorğuda ən çox 60 rezervi ləğv edir (MSA-44), ayrıca partiya lazım olmur.
- Müəllimin səbəbi: ləğvdə həmişə, aralığı bitirəndə yalnız başlamamış rezerv varsa, günü bağlayanda həmişə. Səbəb
  rezervin `cancel_reason`-ında qalır və yalnız iki tərəfin `/office-hours` ekranındadır; bildiriş, e-poçt, push, iCal,
  audit və statistikada yoxdur. Bağlanmış gün və ləğvin səbəbi 90 gündən sonra `retention.purge`-də silinir.
- Bildiriş: tətbiqdaxili başlıq qarşı tərəfi adlandırır (`email=False`), e-poçtun başlığı adsızdır
  (`comms.notify_email` ayrıca çağırılır), mətn yalnız tarix və vaxtdır; `schedule` push-da növün adıdır (MSA-42).
- Xatırlatma: `reminders.sla` (15 dəq) pillələri `day:s`, `day:t`, `hour:s`, `hour:t` kimi `reminders_sent`-ə yazır;
  pillə 15 dəq əvvəldən gedir, sakit saata düşən pillə sakit saatın başlanğıcına çəkilir; 24 s pilləsi vaxtından 2
  saat sonra artıq getmir (dayanmadan sonra səs-küy olmasın), 1 s pilləsi görüşə qədər keçərlidir.
- Kampus köməkçisi (`assistant/service.py`) müəllimin aralıqlarını onlayn ünvansız oxuyur (`office_hours.hours_of`), birdəfəlik
  tarixi tarix kimi yazır (MSA-41).
- Statistika (`GET /api/office-hours/stats`): dekanlıq öz fakültə qrantlarının kafedralarını, kafedra müdiri qrantlarının
  kafedra və fənlərini (qrantsız: öz kafedrası) görür; dövr dünənə qədər 30 tam gündür.
- Tələbə ekranındakı «Mesaj yaz» `#/messages?to={müəllim}`-ə aparır: B4-ün gələn qutusu bu parametri qəbul etməlidir.
- `GET /api/office-hours/closed`, `POST /api/office-hours/reopen` planda yox idi: səhvən bağlanan günü açmaq üçün (ləğv
  olunmuş rezervlər ləğvdə qalır).

## 11. Qurma qeydləri (B4, 2026-12-21)

- `mdLite` ayrıca saf modul `frontend/js/mdlite.js`-dədir (importsuz), `core.js` onu ixrac edir: Node testi
  (`tests/unit/test_mdlite.py`) brauzersiz işlədir. Keçid `[mətn](ünvan)` sintaksisi yoxdur: yalnız çılpaq `https://`
  ünvanı keçid olur, mətni ünvanın özüdür (MSA-31).
- Ekranın sinif adları `dm-` ilə başlayır: `.msg` və `.msg-meta` artıq `app.css`-də AI söhbətinin və dəstək yazışmasınındır.
- Mesajın cavabında `editable` var (`_show`): «Redaktə et» düyməsi universitetin redaktə pəncərəsini serverin saatı ilə
  bilir (brauzerin saat qurşağı fərqli ola bilər); pəncərə ekranda açıq qalıbsa server 403 ilə səbəbi deyir.
- Sorğu ritmi: açıq söhbət 5 s, 2 dəq hərəkətsizlikdən sonra 15 s, gizli tabda heç nə (görünəndə dərhal), siyahı 30 s;
  nişan `shell.js`-in mövcud 30 s `badges` sorğusundadır. Köhnə səhifələr açılıbsa siyahı avtomatik yenilənmir.
- «Siniflərim»in sinif səhifəsində «Sinif söhbəti» `#/messages/class?course=&group=&sub=`-ə aparır: söhbət varsa açılır,
  yoxdursa həmin sinif işarələnmiş «Sinif söhbəti aç» pəncərəsi.
- `#/messages?to={id}` söhbəti açır və ya tapır (qəbul saatlarının «Mesaj yaz»-ı); söhbətdəki «Qəbula yazıl»
  `#/office-hours?teacher={id}`-ə aparır (`office-hours.js` bu parametri qəbul edir).
- Telefonun alt panelində «Mesajlar» nişanla: tələbədə «Tutor»un, müəllimdə «Studiya»nın, kafedra müdirində
  «Nəzarət»in, dekanlıqda «Xəbərlər»in yerini tutur (hamısı menyuda qalır). Akademik ofisə menyuda «Mesaj şikayətləri».
- a11y `SCREENS`: planın 9 ekranından `office-hours-stats` B3-də `staff-office-hours` adı ilə əlavə olunmuşdu; qalan 6-sı
  (`inbox`, `inbox-conversation`, `inbox-new`, `class-channel`, `message-reports`, `message-report`) B4-də.
- e2e: `tests/e2e/messaging.js` (`tests/integration/test_messaging_page.py`); moderator kimi `academic_office` demo girişi
  (ofis istifadəçisinin `msg_review` saatlıq həddini moderasiya testləri işlədir).

## 12. Qurma qeydləri (B5, 2026-12-22)

- Adminin cəmləri (`GET /api/admin/messaging`) əvvəl bütün mesajları sayırdı. İndi `messages` əvəzinə `messages_30d`
  qaytarır: son 30 günün mesajları vaxt indeksi ilə sayılır. 200 000 mesajda bütün cədvəlin sayılması plan testini
  pozurdu. Aktiv məhdudiyyətlər üçün `0523_messaging_scale.sql` indeksi əlavə olundu: `messaging_restrictions(until)`.
- Bildiriş növbəsinin başı əvvəl `ORDER BY id LIMIT 1` ilə tapılırdı. İndi `WHERE id = (SELECT MIN(id) …)` işlənir.
- `chat` ssenarisi köhnə bir problem tapdı. Müəllimin Radar nişanı hər 30 saniyəlik sorğuda analizi canlı hesablayırdı.
  Keş 24 yazı saxlayırdı. Ona görə 40 müəllimdə işləyici qapısı dolurdu və cavablar 503 olurdu.
  İndi `radar.summary` hər fənnin yüksək riskli tələbələrini `radar_course_high` ayarına yazır. Nişan buradan
  `radar.teacher_high` ilə oxunur. Bu, Task 42-nin (PERF-F1) heyət nişanı üçün seçdiyi yoldur.
- MSA-34-ün ekran hissəsi B5-də tamamlandı. Məxfilik bildirişinə mesajlaşma bölməsi əlavə olundu. Boş söhbətdə bir
  sətir göstərilir. Planda «akademik ofis» yazılıb, mətnlərdə qlossariyə görə «tədris hissəsi» işlənir.
- Demo yazışmanı mövcud mesajlaşma testləri boş başlanğıcla yazmışdı. Onlar indi `msgfix.without_demo()`-nu çağırır.
  Qəbul saatlarının köhnə testləri `office_hours`-u əvvəlcə boşaldır. Testlərin məqsədi dəyişməyib.
