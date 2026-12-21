# Messaging (Task 52): təhlükəsizlik düzəlişləri

Tarix: 2026-12-21. Baxılan: `final-plan.md` (baza `985a207`), `decisions.md`, kod (`legacy/common.py`, `core/web.py`,
`core/security.py`, `modules/{classwork,comms,qa,identity,journal,exam}`, `legacy/r_core.py`, `r_admin.py`,
`frontend/sw.js`, `core.js`, `infra/Caddyfile`). Şübhəli nöqtələr `HEAD`-in ayrıca surətində (demo, port 5520) sübut
olunub: §0.

Bu sənəd planı əvəz etmir, ona əlavədir. Ziddiyyətdə bu sənəd əsasdır. Hər düzəlişin id-si `MSA-nn`-dir (əvvəlki
proqramların `SA-nn`-ləri ilə qarışmasın). P0: onsuz paket təhvil verilmir. P1: proqram bitənə qədər qurulur.
Testlər, başqa yer yazılmayıbsa, `tests/security/test_messaging_authz.py`-dədir.

## 0. Sübut olunanlar (kod və işləyən surət)

| № | İddia | Sübut | Nəticə |
|---|---|---|---|
| P1 | `comms.withdraw` bir oxucu üçün çağırılanda bütün kanalın yarımçıq fan-out-unu silir | `comms/repo.py:171` `DELETE FROM notify_fanout WHERE link = ?`; surətdə 300 alıcılı sətir bir oxucunun `withdraw`-undan sonra 0 | MSA-21 |
| P2 | Qəbul saatlarında tələbəyə onu öyrətməyən müəllim təklif olunur | `qa/repo.py:188` qrupa baxmır; demo bazada 3 tələbəyə bölməsi onların qrupunu örtməyən müəllim çıxır | planın OH-02-si doğrudur; MSA-40 |
| P3 | Onlayn görüş keçidi rezervdən əvvəl hamıya verilir | `qa/domain.py:102` `free_slots` hər boş slotla `online_url` qaytarır | MSA-41 |
| P4 | Rezervin mövzusu e-poçtla gedir | `qa/office_hours.py:88`: bildirişin mətni ad + mövzunun 60 simvolu; `schedule` `EMAIL_OFF`-da deyil (`comms/domain.py:28`) | MSA-42 |
| P5 | `audit` cədvəlini admin və leader oxuyur | `r_admin.py:133` `roles=("admin","leader")` | MSA-13, MSA-33, MSA-07 |
| P6 | İzlənən imtina hər 4xx-dir (401, 429 istisna) | `legacy/common.py:380` | MSA-07 |
| P7 | Dəyişiklik edən hər sorğu `events` sətri yazır | `legacy/common.py:340` (`total_changes`) | MSA-50 |
| P8 | Push-da mətn və ad getmir, mövzu başlığı heşdir | `comms/service.py:469–471`, `domain.py:191` | planın §1.2-si doğrudur; MSA-20 testlə bərkidir |
| P9 | Giriş jurnalında sorğu sətri yoxdur (axtarış sözü yazılmır) | `core/web.py:448` yalnız `path`; `infra/Caddyfile:7` jurnal yoxdur | əlavə nəzarət lazım deyil |
| P10 | CSRF: yazı sorğuları `cross_site` + JSON; xam yükləmə də | `core/web.py:389–396` | əlavə nəzarət: GET heç nə dəyişməsin (MSA-50) |
| P11 | İmtahan sessiyası başqa marşruta çatmır | `legacy/common.py:327` | qalan boşluq: adi sessiya ilə ikinci cihaz (MSA-09) |
| P12 | `classwork.file_for` sahibinə `purpose`-dan asılı olmayaraq verir, başqasına `message` faylını vermir | `classwork/service.py:1872`, `:1879` | zərərsizdir (öz faylı); MSA-15 testlə bərkidir |

Müşahidə (bu proqramın işi deyil, «cleanup»a ötürülür): `infra/Caddyfile:11` gövdəni 16 MB-da kəsir, `filecheck.MAX_FILE`
25 MB-dır: prod-da 16–25 MB arası fayl 413 alır.

## 1. Kim nəyi oxuyur və dəyişir (qısa model)

| Aktor | Planla çata bilər | Qalan risk → düzəliş |
|---|---|---|
| Tələbə | öz 1:1-ləri, öz sinfinin söhbəti | başqasının fayl id-sini qoşmaq (MSA-15), redaktə ilə sübutu silmək (MSA-10), qeyd ilə susdurmanı keçmək (MSA-23), imtahan vaxtı yazışmaq (MSA-09) |
| Başqa qrupun/fənnin müəllimi | heç nə (404) | bütün fənn üçün kanal açmaq (MSA-04), nəzarətsiz qalan kanal (MSA-05) |
| Dekanlıq, kafedra müdiri | heyət söhbəti, qəbul statistikası | rolun qarışması (MSA-03), bağlama səbəbi və kiçik saylar (MSA-43) |
| Akademik ofis | yalnız şikayətin surəti | öz işinə baxmaq (MSA-11), kütləvi açma və oğurlanmış sessiya (MSA-12), surətdə üçüncü şəxslər (MSA-14) |
| Admin, leader | saylar | `audit` vasitəsilə kimin kimlə yazışdığı (MSA-07, MSA-13, MSA-33) |
| Baza və fayla çıxışı olan | hər şey (şifrələnmir) | sənəddə açıq yazılır, uçdan-uca şifrələmə vəd olunmur, ehtiyat nüsxə müddəti (MSA-34); insident çıxarışı yalnız auditli əmrlə (MSA-16) |
| Oğurlanmış sessiya | sahibinin bütün yazışması | ortaq kompüterdə qaralama (MSA-30), moderatorun açması ikinci amillə (MSA-12) |
| XSS | — | `mdLite`, ad, fayl adı, keçid, qeyd (MSA-31) |
| LLM-ə sızma, prompt inyeksiyası | — | mesaj heç vaxt indeksə və LLM-ə getmir (MSA-32) |

## 2. Düzəlişlər

### A. Giriş və obyekt yoxlamaları

**MSA-01 (P0, B1). Yoxlamanın sırası və vahid 404.**
Təhdid: id-li marşrutda cavabın fərqi (400/403/409/429 və 404) yad söhbətin, mesajın, faylın, şikayətin mövcudluğunu
bildirir. Nəzarət: hər id-li handler bir köməkçidən keçir (`_conv_for`, `_message_for`, `_file_for`, `_report_for`);
sıra: rol → obyekt və üzvlük (404) → vəziyyət (`why`) → gövdə (400) → limit (429). Mesaj id-si ilə gələn marşrut
(`edit`, `delete`, `report`, `hide`) söhbəti mesajdan tapır və üzvlüyü ondan sonra yoxlayır. `after`/`before` həmişə
`conversation_id = ?` şərti ilə işləyir. Test: parametrli: `/api/messaging/` altındakı hər id-li marşrut üçün mövcud
olmayan id və əhatədən kənar id-nin cavabı (status, gövdə, başlıqlar `X-Request-Id`-dən başqa) bayt-bayt eynidir;
gövdə düzgün və yanlış olanda da eynidir; marşrut siyahısı `matrix.json`-dan oxunur (yeni marşrut testə özü düşür).

**MSA-02 (P0, B1). Matris.**
Təhdid: admin, leader və ya imtahan sessiyası mesaj marşrutuna çatır. Nəzarət: `/api/messaging/` marşrutlarının
`roles`-unda `admin` və `leader` yoxdur; `academic_office` yalnız `/api/messaging/reports…`-dadır; heç bir marşrutda
`scope="exam"` yoxdur; `GET /api/admin/messaging` yalnız saylardır (cavabda sətir, ad, id yoxdur). Test:
`test_authz_matrix.py` + admin, leader və `exam:{id}` sessiyası ilə bütün marşrutlar 403.

**MSA-03 (P0, B1). Əhatə sessiyanın roluna görədir.**
Təhdid: bir neçə rolu olan şəxs (müəllim + dekanlıq qrantı) başqa rolunun gücü ilə söhbət açır; gələn qutusu rol
dəyişəndə başqasına görünmür, amma yazı hüququ qarışır. Nəzarət: gələn qutusu şəxsə görədir; `can_write` və söhbət
açmaq yalnız sessiyanın hazırkı rolu ilə hesablanır (`journal.unit_scope` da belədir, `journal/service.py:483`);
`domain.staff_pair` hər iki tərəfin rolunu faktlardan alır, sorğudan yox. Test: dekanlıq qrantı olan müəllim müəllim
sessiyasında başqa kafedranın müəlliminə 404, dekanlıq sessiyasında 201 alır; tələbə rolunda olan şəxs heç vaxt
`staff_pair`-ə düşmür.

**MSA-04 (P0, B1). Kanalın hədəfi əhatədən geniş ola bilməz.**
Təhdid: yarımqrupun seminar müəllimi `group_id = 0` (bütün fənn) və ya başqa yarımqrup üçün kanal açır və bütün axını
oxuyur, yeri tutur. Nəzarət: hər hədəf çağıranın `scope()` elementlərindən biri ilə tam örtülür; `group_id = 0`
yalnız əhatəsi `[([], None)]` olana; `PUT …/state` və moderasiya yalnız hədəflərdən birini örtən müəllimə. Test:
seminar müəllimi bütün fənn və qonşu yarımqrup üçün 404 alır; öz yarımqrupu 201.

**MSA-05 (P0, B1). Nəzarətsiz kanalda tələbə yazmır.**
Təhdid: müəllim bölmədən çıxır və ya hesabı dondurulur; tələbələr moderatorsuz kanalda yazışır. Nəzarət: tələbənin
yazısı üçün hədəfi örtən ən azı bir aktiv müəllim canlı yoxlanır; yoxdursa 403 `why=paused`. Fənnin semestri bitəndə
kanal yalnız oxunur. Test: bölmənin müəllimi `teacher_id`-dən çıxarılır → tələbə 403, oxuyur; yeni müəllim təyin
olunanda yazır.

**MSA-06 (P0, B1). Yazı qaydaları kilid altında oxunur.**
Təhdid: iki işçi proses eyni anda «ardıcıl 5 mesaj», «eyni mətn 3 dəfə», `UNIQUE(a_id, b_id)` və redaktə pəncərəsini
keçir. Nəzarət: göndərmə, redaktə, silmə, gizlətmə, qərar `repo.lock(c)` (`BEGIN IMMEDIATE`) ilə başlayır və yoxladığı
vəziyyəti ondan sonra oxuyur; vaxt yalnız `store.now()`; müştərinin göndərdiyi vaxt və id qəbul olunmur. Test: iki
paralel göndərmə ilə 6-cı mesaj keçmir; eyni cütə iki paralel `POST /conversations` bir söhbət verir.

**MSA-07 (P0, B1). İmtina izi sosial qrafı `audit`-ə yazmır.**
Təhdid: `/api/messaging/` `TRACED_WRITES`-a düşəndə hər adi imtina (`why=not_taught`, `wait_reply`, `restricted`,
`paused`, boş mətnin 400-ü) `audit` sətridir: yolunda söhbət id-si var, admin və leader oxuyur (P5), jurnal şişir.
Nəzarət: mesajlaşmada yalnız 404 və kodsuz 403 izlənir; `why` kodlu 403 və 400 izlənmir (`_trace_refusal`-da prefiksə
görə status dəsti və ya kodların `UNTRACED_CODES`-a əlavəsi). Adi göndərmə, oxuma, susdurma `store.audit` yazmır.
Test: `traced()` yad id-yə yazı üçün bir sətir verir; `wait_reply`, `restricted`, boş mətn üçün sətir yoxdur; 100
adi mesajdan sonra `audit`-də `messaging` obyektli sətir yoxdur.

**MSA-08 (P1, B1). Təkrar göndərmə mesajı ikiləşdirmir.**
Təhdid: 503 + `Retry-After`-dən sonra müştəri təkrar göndərir; mesaj iki dəfə yazılır, iki bildiriş gedir. Nəzarət:
müştəri `key` (1–40 simvol) göndərir; `UNIQUE(author_id, client_key)`; təkrar eyni mesajı 200 ilə qaytarır. Test: eyni
`key` ilə iki sorğu bir sətir, bir bildiriş; yük ssenarisində dublikat 0.

**MSA-09 (P1, B2). İmtahan zamanı mesajlaşma.**
Təhdid: imtahan sessiyası bağlıdır (P11), amma tələbə ikinci cihazda adi sessiya ilə sinif söhbətində cavab alır və
verir. Nəzarət: `exam.service.taking(c, [uid])` doğru olan tələbə üçün `/api/messaging/` (oxu da) 403 `why=exam`;
push onsuz da gözləyir (`comms/service.py:627`). Sorğu indeksli və sabitdir. Test: imtahanı gedən tələbə söhbəti
oxuya və yaza bilmir, bitəndən sonra hər şey yerindədir; plan testində skan yoxdur.

### B. Sübut, moderasiya, şikayət

**MSA-10 (P0, B2). Redaktə sübutu silmir.**
Təhdid: təhqir göndərilir, qarşı tərəf oxuyur, müəllif 15 dəqiqə ərzində «salam» ilə əvəz edir; şikayətin surəti
zərərsiz mətni saxlayır. Plan yalnız silməni bağlayıb (§1.6). Nəzarət: ilk redaktədə əvvəlki mətn `messages.first_text`-ə
yazılır, 30 gün saxlanır, heç bir marşrutla verilmir (ixrac da daxil), şikayətin surətinə «redaktədən əvvəl» kimi
düşür; `messaging.purge` 30 gündən sonra silir. Məxfilik sənədində yazılır. Test: göndər → redaktə → şikayət: surətdə
hər iki mətn var; `GET` cavablarında və ixracda `first_text` yoxdur; 31-ci gün sütun boşdur.

**MSA-11 (P0, B2). Moderator tərəf olduğu işi görmür.**
Təhdid: akademik ofis qrantı olan müəllim öz söhbətinin şikayətinə baxır. Plan yalnız «müəllifdir» halını bağlayır.
Nəzarət: moderator şikayətçi, müəllif, 1:1-in tərəfi, kanalın hədəfini örtən müəllim və ya surətdə mesajı olan şəxs
olanda şikayət onun üçün yoxdur (siyahı, say, 404). Heç bir moderatorun görə bilmədiyi şikayət `ops.check`-də
xəbərdarlıqdır (mətnsiz). Test: beş halın hər biri 404 və siyahıda yoxdur; nişan sayı da onu saymır.

**MSA-12 (P0, B2). Şəxsi mətnin açılması: ikinci amil, hədd, tam iz.**
Təhdid: oğurlanmış moderator sessiyası və ya maraqlı moderator bütün şikayətləri ardıcıl açır. Nəzarət:
`POST /reports/{id}/open` `stepup=True` (prod); hədd `msg_review` 30/saat, aşanda 429 və universitet-geniş akademik
ofisə və adminlərə mətnsiz xəbərdarlıq; surət yalnız `open` cavabında və yalnız `reviewing` vəziyyətində açan şəxsə
verilir, hər təkrar oxunuş da `messaging_review` sətridir; `Cache-Control: no-store`. Test: prod-da ikinci amilsiz 403
`step_up_required`; 31-ci açma 429; `GET /reports` və `GET /reports/{id}` cavablarında `snapshot` açarı yoxdur; iki
oxunuş = iki audit sətri.

**MSA-13 (P0, B2). Auditdə mətn və tərəflər yoxdur.**
Təhdid: `messaging_review` sətrinin səbəbini və `detail`-ini admin və leader oxuyur (P5). Nəzarət: `detail` yalnız
`#şikayət_id` və moderatorun yazdığı səbəbdir; mesaj mətni, tərəflərin adı və id-si heç bir `audit`, `events`,
`job_runs` sətrinə və `stderr` jurnalına düşmür; ekranda səbəb sahəsinin altında «Mesajdan sitat gətirməyin» yazılır.
Test: mesaja unikal nişan sözü yazılır; şikayət, açma, qərar, insident, purge və işlərdən sonra `audit.detail`,
`events`, `job_runs.result`, `notifications`, `outbox`, `push_outbox` cədvəllərində bu söz yoxdur.

**MSA-14 (P0, B2). Surət minimumdur və dəyişmir.**
Təhdid: kanal şikayətində ətrafdakı 5+5 mesaj üçüncü tələbələrin adını və mətnini moderatora açır; surət sonradan
dəyişdirilir. Nəzarət: kanal surətində şikayətçi və müəllifdən başqa müəlliflər «Üzv 1», «Üzv 2» kimi yazılır,
onların faylları surətə düşmür; 1:1-də hər iki tərəf adı ilə. `0521` triggeri: `snapshot` yazıldıqdan sonra yalnız
NULL-a keçə bilər (bağlanandan sonrakı təmizləmə), `reason`, `reporter_id`, `author_id`, `message_id` dəyişmir. Test:
kanal surətində üçüncü şəxsin adı və id-si yoxdur; `UPDATE … SET snapshot = '…'` trigger xətası verir (`behind()`
üsulu ilə).

**MSA-15 (P0, B1). Qoşma: sahiblik, məqsəd, bir dəfə.**
Təhdid: göndərən mesajına başqasının fayl id-sini yazır (IDOR) və ya öz tapşırıq faylını; eyni fayl iki mesaja
qoşulur və birinin silinməsi o birini qırır. Nəzarət: qoşulan id `owner_id = göndərən AND purpose = 'message'` və
`message_files`-də yoxdur; əks halda bir 400 (yad və mövcud olmayan id eyni cavab). `GET /api/messaging/files/{id}`:
qoşulmamış fayl yalnız sahibinə; qoşulmuş fayl mesajın bugünkü oxucularına; silinmiş mesajın faylı heç kimə,
gizlədilmişinki yalnız müəllifə; `audit_read` **qoyulmur** (qarşı tərəfin oxuması məqsəddir, «kim kimin faylını açdı»
sətri sosial qrafı `audit`-ə yazardı). `attachment`, `sandbox` CSP, `no-store`. Moderator üçün MSA-17. Test: yad və
`submission` fayl id-si 400; ikinci mesaja qoşma 400; kanaldan çıxan tələbə 404; `/api/files/{id}` və
`/api/classwork/files/{id}` mesaj faylını sahibindən başqasına vermir; yükləmədən sonra `audit`-də `read_file` yoxdur.

**MSA-16 (P1, B2). İnsident: saxlama və auditli çıxarış.**
Təhdid: ciddi halda (təhdid, təqib) surətdən kənar yazışma lazımdır; marşrut yoxdur, yəni kimsə bazanı birbaşa
oxuyacaq: izsiz və məhdudiyyətsiz. Saxlama müddəti də sübutu silə bilər. Nəzarət: `incident` qərarı həmin söhbətə
saxlama qoyur (`hold_until`, ən çox 365 gün: `purge` mesajı, `first_text`-i, silinmiş mətni və faylı silmir);
`manage.py messaging-extract --report ID --by USER --reason "…"` yalnız `incident` vəziyyətində olan şikayətin
söhbətini, yalnız şikayət olunan müəllifin və şikayətçinin mesajlarını fayla yazır, `audit` sətri
`messaging_extract` (kim, şikayət, səbəb, sətir sayı) yazır; veb marşrutu yoxdur. `docs/runbooks/messaging-moderation.md`
kimin icazə verdiyini yazır (akademik ofisin rəhbəri, yazılı). Test: `incident` olmayan şikayət üçün əmr çıxış kodu 2
verir və heç nə yazmır; saxlamada olan söhbətin mesajı müddətdən sonra da qalır, saxlama bitəndə silinir.

**MSA-17 (P1, B2). Şikayət olunan faylı moderator oxuya bilir, başqasını yox.**
Təhdid: təhqir fayldadır; moderator onu görə bilmir (qərar kor verilir) və ya ümumi fayl marşrutu ilə başqa fayllara
çatır. Nəzarət: `GET /api/messaging/reports/{id}/files/{fid}` yalnız `reviewing` vəziyyətində, yalnız şikayət olunan
mesajın faylları, açan moderatora; hər yükləmə `messaging_review` sətri; açıq şikayətin faylının baytı `purge` və
yetim təmizləməsindən qorunur. Test: kontekst mesajının faylı 404; bağlanandan sonra 404; `messaging.files` işi
açıq şikayətin faylını silmir.

**MSA-18 (P0, B2). Sanksiya yalnız insan qərarıdır və təcrid etmir.**
Təhdid: kütləvi yalan şikayətlə tələbə və ya müəllim susdurulur; məhdudlaşdırılan tələbə müəllimlə əlaqəsiz qalır.
Nəzarət: şikayətlərin sayı heç bir avtomatik nəticə vermir; məhdudiyyət yalnız `decide` ilə, ən çox 30 gün; məhdud
tələbə oxuyur, şikayət edir, qəbula yazılır və tapşırıq şərhi yazır; kanalda müəllimin susdurması `silenced_by` ilə
qalır və həmin tələbənin müəllimə 1:1 yazmasına və şikayətinə mane olmur. Test: 10 şikayətdən sonra müəllif yazır;
məhdud tələbə `report` və `office-hours/book` üçün 200/201 alır.

**MSA-19 (P1, B2). Şikayətçi gizlidir.**
Təhdid: kanalda müəllif kimin şikayət etdiyini öyrənir və qisas alır. Nəzarət: `reporter_id` heç bir cavabda,
bildirişdə və müəllifin ixracında yoxdur; müəllifə gedən qərar bildirişi şikayətçini, mesaj id-sini və vaxtı
adlandırmır; `INVENTORY`: `message_reports.author_id` `(None, K)` səbəbi ilə sənəddə, `reporter_id` öz ixracında
surətsiz. Test: müəllifin ixracında və bildirişində şikayətçinin id-si və adı yoxdur.

### C. Bildiriş, push, e-poçt

**MSA-20 (P0, B2). Mesajın mətni bildiriş cədvəllərinə düşmür.**
Təhdid: `store.notify`-ın `body`-si `notifications`-da 365 gün qalır (mesaj silinsə, gizlədilsə, müddəti bitsə də),
ixraca düşür; `email=True` olsa SMTP ilə serverdən çıxır. Nəzarət: `dm` və `channel` bildirişinin `body`-si boşdur;
başlıq 1:1-də «{ad} sizə yazdı», kanalda fənnin kodu; `email=False` həmişə; `dm`, `channel`, `moderation`
`PUSH_BODY` və `PUSH_TITLE`-də yoxdur və bunu test saxlayır. Test: MSA-13-ün nişan sözü testi; `push_outbox.payload`
az/en/ru-da yalnız növün adı və `/messages/{id}` keçididir; `comms.domain`-də bu üç növ `PUSH_BODY | PUSH_TITLE`-ə
əlavə olunsa test qırılır.

**MSA-21 (P0, B2). Oxuyanın bildirişi götürülür, başqalarınınkı yox (P1).**
Təhdid: kanalı ilk oxuyan üzv `comms.withdraw` ilə 300 nəfərin yarımçıq fan-out-unu silir: qalanlar xəbər almır
(istənilən üzv bunu qəsdən edə bilər). Nəzarət: `comms.service.withdraw_own(c, link, uid, kinds)` yalnız həmin
şəxsin `notifications`, `push_outbox` və `outbox` sətirlərini götürür, `notify_fanout`-a toxunmur; mesajlaşma yalnız
onu çağırır. Test: 300 üzvlü kanalda mesaj, bir üzv oxuyur, `notify.fanout` işləyir: qalan 299 nəfərin bildirişi
var.

**MSA-22 (P0, B2). Yığılma kanalda da işləyir və yazı qısadır.**
Təhdid: heç vaxt kanalı açmayan üzvün `channel_reads` sətri yoxdur: hər mesaj ona yeni bildiriş və push verir (30
mesaj/dəq × 300 üzv). Nəzarət: bildiriş yazılanda sətir yaradılır (`notified_id`); oxunmamış kanal üçün şəxsə bir
bildiriş sətri və bir gözləyən push; kanala yazan sorğu üzv sayından asılı olmayan sayda sətir yazır, qalanı
`notify.fanout` işindədir. Test: heç kimin açmadığı 300 üzvlü kanala 40 mesaj = hər üzvə 1 bildiriş və 1 push sətri;
yazı sorğusunun dəyişdirdiyi sətir sayı 5 və 300 üzvdə eynidir; `ZEKA_TX_GUARD` keçir.

**MSA-23 (P0, B2). Qeyd susdurmanı təqib üçün keçmir.**
Təhdid: tələbə onu susdurmuş sinif yoldaşını hər mesajda `@` ilə qeyd edir. Nəzarət: qeyd id ilə gəlir (ad mətndən
oxunmur), yalnız bugünkü üzv, mesajda ən çox 5; susdurulmuş kanalda yalnız **müəllimin** qeydi bildiriş verir,
tələbənin qeydi vermir; qeyd bildirişi də yığılır (kanal üçün şəxsə bir oxunmamış). Test: 6 qeyd 400; susdurmuş
tələbəyə tələbənin qeydi bildiriş vermir, müəllimin qeydi verir; 20 qeyd = 1 bildiriş.

**MSA-24 (P1, B2). E-poçt xülasəsində ad və mətn yoxdur.**
Təhdid: poçt qutusu universitetdən kənara yönləndirilir və ya paylaşılır; «kim sizə yazdı» serverdən çıxır. Nəzarət:
`messaging.digest` yalnız sayları yazır («3 oxunmamış şəxsi mesaj, 2 sinif söhbəti») və portala keçid; ad, fənn adı,
mətn yoxdur; yalnız aktiv hesaba; `tenant.messaging.enabled = false` olanda getmir. Test: məktubun mətnində
göndərənin adı və nişan sözü yoxdur; dondurulmuş hesaba məktub yoxdur.

### D. Mətn, brauzer, LLM

**MSA-30 (P0, B4). Brauzerdə iz qalmır.**
Təhdid: korpusun ortaq kompüterində növbəti istifadəçi qaralamanı və ya keşdən söhbəti oxuyur. Nəzarət: qaralama və
mesajlar `localStorage`, `sessionStorage`, `IndexedDB` və `Cache`-ə yazılmır; `sw.js`-ə `fetch` dinləyicisi və keş
əlavə olunmur; çıxışda söhbət DOM-dan silinir; bütün cavablar `no-store` (defolt, `core/web.py:538`). Test:
`tests/e2e/messaging.js`: yazı sahəsinə mətn, çıxış, başqa hesabla giriş: saxlanclarda və DOM-da mətn yoxdur; vahid
test: `inbox.js` və `office-hours.js`-də `localStorage`/`sessionStorage` sözü yoxdur, `sw.js`-də `fetch` yoxdur.

**MSA-31 (P0, B1 server, B4 ekran). Mətn və adlar zərərsizdir.**
Təhdid: XSS (mətn, ad, fayl adı, fənn adı, qeyd, axtarış vurğusu, `why`), keçidin saxta mətni, sətir istiqamətini
dəyişən simvollarla aldatma, server tərəfdə keçidin açılması (SSRF). Nəzarət: server yalnız xam mətn saxlayır; `Cc`
(`\n`, `\t` istisna) və istiqamət simvolları (U+202A–202E, U+2066–2069, U+200B–200F) 400; `mdLite` əvvəl `esc`,
sonra işarələr; yalnız `https://` avtokeçid, keçidin mətni ünvanın özüdür (`[mətn](ünvan)` yoxdur),
`rel="noopener noreferrer nofollow"`, `target="_blank"`; şəkil və HTML yoxdur; server heç bir keçidi açmır (önbaxış
yoxdur); qeyd adı üzv siyahısından `html` şablonu ilə yazılır; ekranlarda `raw()` yalnız `mdLite` nəticəsi üçündür.
Test: UI-01-in Node yoxlaması + `"><img src=x onerror=…>`, `https://a" onmouseover="x`, `javascript:`,
`https://a.az@evil.example` (göstərilən mətn tam ünvandır) və U+202E; brauzer testində `window.__x` təyin olunmur və
CSP pozuntusu jurnalı boşdur; fayl adı `<svg onload>` olan qoşma siyahıda mətn kimi görünür.

**MSA-32 (P0, B1). Mesaj LLM-ə, axtarış indeksinə və xarici çıxışlara düşmür.**
Təhdid: «tutor» proqramı (Task 51) tələbə kontekstini genişləndirərkən yazışmanı indeksə və ya xarici LLM-ə
göndərir; mesajdakı mətn tutorun cavabını idarə edir (prompt inyeksiyası); vebhuk və ya ixrac mesajı aparır.
Nəzarət: `modules/messaging` `engine`-dən yalnız `tokens` və `stem` götürür; `store.log_index`, `INDEX`, `llm_chat`,
`integration.webhooks`, `integration.export` çağırmır; `legacy/tutor.py`, `engine.py`, `modules/assistant`,
`modules/ai`, `modules/integration`, `modules/insight` (saylardan başqa) mesaj cədvəllərini oxumur və
`messaging`-i import etmir; qoşmaların mətni çıxarılmır (`classwork.similarity` yalnız `submission_files`-i oxuyur).
Test: `tests/unit/test_layers.py`-də yeni qayda (import və cədvəl adlarının axtarışı: `messages`, `message_terms`,
`message_reports`, `conversations` yalnız `messaging/repo.py`, `identity/repo.py` INVENTORY və miqrasiyalarda);
nişan sözlü mesajdan sonra tutorun və kampus köməkçisinin cavabında və `INDEX`-də söz yoxdur.

**MSA-33 (P0, B1). Saylar və hadisələr şəxsi qrafı açmır.**
Təhdid: `events`, `GET /api/admin/messaging` və rəhbərlik göstəriciləri «kim kimə nə qədər yazır»ı verir. Nəzarət:
admin cavabı yalnız universitet üzrə cəmlərdir (söhbət, mesaj, açıq şikayət, saxlanan bayt); şəxs, cüt, fənn, qrup
üzrə bölgü yoxdur; `events` sətri yalnız endpoint adını daşıyır (mövcud forma), söhbət id-si yox. Test: cavabın
açarları sabit siyahıdır və dəyərləri ədəddir.

### E. Məxfilik, saxlama, ixrac

**MSA-34 (P0, B2). Sənəd həqiqəti yazır.**
Təhdid: istifadəçi yazışmanı uçdan-uca gizli sayır. Nəzarət: `docs/privacy/data-inventory.md` və məxfilik bildirişi:
mesajlar bazada şifrələnmədən saxlanır; kim, nə vaxt oxuya bilər (şikayət surəti, insident çıxarışı, hər ikisi
auditli); silinmiş və redaktədən əvvəlki mətnin 30 günü; saxlama müddəti; şifrəli ehtiyat nüsxələrdə silinmiş mesajın
nüsxə müddəti qədər qalması; xarici xidmətlərə getməməsi (push-da mətn yoxdur). Yeni söhbətin ilk açılışında bir
sətir: «Yazışma universitetin qaydalarına tabedir; şikayət olunan mesajı akademik ofis oxuya bilər.» Test:
`test_privacy.py` (INVENTORY) + sənədin yoxlama siyahısı SC-04-də.

**MSA-35 (P0, B2). İxrac başqasının gizli mətnini vermir.**
Təhdid: `INVENTORY` şərti cədvəli sətir-sətir verir: qarşı tərəfin silinmiş, gizlədilmiş mesajının mətni,
`first_text`, `hidden_by`, şikayət surəti ixraca düşür. Nəzarət: `OMIT["messages"] = ("first_text", "hidden_by")`,
`OMIT["message_reports"] = ("snapshot", "open_reason", "decision_note", "opened_by", "decided_by")`; ixrac
`deleted_at` və ya (başqasının) `hidden_at` dolu sətrin `text` və `files` sahəsini boş verir (`VIA`); kanaldan yalnız
öz mesajları; `message_terms` ixraca düşmür. Test: qarşı tərəf mesajı silir → ixracda sətir var, mətn yoxdur; kanalda
başqasının mesajı yoxdur; ixracda `snapshot` və `first_text` açarı yoxdur.

**MSA-36 (P1, B2). Silmə: kanalda mətn də silinir.**
Təhdid: plan silinən şəxsin mesaj mətnini saxlayır («qarşı tərəfin qeydidir»); kanalda qarşı tərəf yoxdur, mətn isə
şəxsin özü haqqında ola bilər. Nəzarət: silmə 1:1-də müəllifi anonimləşdirir, mətn qalır; kanalda həmin şəxsin
mesajları «silinib» olur (mətn, terminlər, fayl baytı dərhal); açıq şikayətin və insident saxlamasının surəti
bağlanana qədər qalır (səbəbi sənəddə); `conversation_members`, `channel_reads`, `messaging_restrictions`,
`office_bookings` (tələbə tərəfi) silinir. Test: silmədən sonra kanalda şəxsin mətni və faylı yoxdur, 1:1-də mətn var
və ad «silinmiş istifadəçi»dir; açıq şikayətin surəti qalır.

**MSA-37 (P0, B2). Təmizləmə hər nüsxəni silir.**
Təhdid: mesaj silinir, amma `message_terms`, `message_files` baytı, `notifications`, şikayət surəti qalır. Nəzarət:
`messaging.purge` bir mesajla birlikdə terminlərini, fayl sətirlərini (blob: başqa sətir adlandırmırsa), oxu
göstəricilərindən asılı heç nəyi saxlamır; bağlanmış şikayətin surəti 30 gün, insidentinki saxlama bitəndə; partiya
ilə, hər partiya öz tranzaksiyasında. Test: nişan sözlü mesaj müddətdən sonra: bazanın bütün mətn sütunlarında söz
yoxdur (cədvəllər `sqlite_master`-dən oxunur), faylın blobu yoxdur; başqa sətrin adlandırdığı blob qalır.

### F. Qəbul saatları (B3)

**MSA-40 (P0). Əhatə hər addımda.** Təhdid: P2. Nəzarət: müəllim siyahısı, boş yerlər, rezerv və «mesaj yaz»
`classwork.service.teachers_of` ilə; yad müəllimin `hours_id`-si və mövcud olmayan id eyni 404. Test: OH-02 + bayt-bayt
404.

**MSA-41 (P0). Onlayn keçid yalnız rezervi olana.** Təhdid: P3: keçid bütün tələbələrə görünür, dəvətsiz qoşulma.
Nəzarət: boş yerlər cavabında `online: true`, ünvan yoxdur; ünvan yalnız aktiv rezervin sahibinə və müəllimə.
`online_url`: `urlsplit` ilə `https`, host var, istifadəçi hissəsi (`@`) və boşluq yoxdur, ≤ 300; ekranda
`rel="noopener noreferrer"`. Test: rezervsiz tələbənin cavabında ünvan yoxdur; `https://aztu.edu.az@evil.example`,
`https://` (hostsuz) 400.

**MSA-42 (P0). Mövzu serverdən çıxmır.** Təhdid: P4: rezervin mövzusu (şəxsi ola bilər) bildirişin mətnində və
e-poçtda. Nəzarət: rezerv, ləğv və xatırlatma bildirişinin mətnində mövzu və bağlama səbəbi yoxdur (yalnız tarix və
vaxt; ad yalnız tətbiqdaxili başlıqda); mövzu və səbəb yalnız `/office-hours` ekranında, müəllimə və həmin tələbəyə;
müəllimin iCal axınında tələbə və mövzu yoxdur (mövcud TM-E10 qalır), bağlama səbəbi heç bir axında. Test: nişan
sözlü mövzu ilə rezerv: `notifications`, `outbox`, `push_outbox`, müəllimin iCal-ı sözü daşımır.

**MSA-43 (P0). Tutum və statistika heç kimi açmır.** Təhdid: tutumu > 1 olan slotda tələbələr bir-birini görür;
dekanlıq statistikasından kimin gəldiyi və müəllimin bağlama səbəbi (sağlamlıq) çıxır. Nəzarət: tələbəyə yalnız «boş
yer sayı»; rezerv siyahısı tələbəyə yalnız özününkü; `GET /api/office-hours/stats` müəllim üzrə həftəlik saat, slot
sayı, doluluq faizi (rezerv sayı < 5 olanda faiz əvəzinə «az»), bağlanmış gün sayı; ad, mövzu, rezerv id-si, bağlama
səbəbi, günlər üzrə bölgü yoxdur; əhatədən kənar müəllim yoxdur. Test: OH-05 + cavabın açarları sabit siyahıdır;
3 nəfərlik slotda tələbənin cavabında başqa tələbənin id-si və adı yoxdur.

**MSA-44 (P1). Rezerv sui-istifadəsi.** Təhdid: tələbə bütün slotları tutub ləğv edir; günü bağlama 300 bildiriş
yazır. Nəzarət: `oh_book` 10/saat (rezerv və ləğv birlikdə); bir tələbənin bütün müəllimlərlə açıq rezervi ≤ 6;
bağlama bir tranzaksiyada ≤ 60 rezerv (6 saat × 10 nəfər) və `ZEKA_TX_GUARD`-dan keçir; tutum yoxlaması yazı kilidi
altında (plan). Test: 11-ci əməliyyat 429; iki paralel sorğu tutumu aşmır (OH-01).

### G. Miqyas və xərc

**MSA-50 (P0, B1). Sorğu ritmi yazı etmir.**
Təhdid: 5 saniyəlik sorğu hər dəfə `last_read_id` yeniləyir: yazı kilidi, `events` sətri (P7: gündə milyonlarla),
`ZEKA_HANDLERS = 2` qapısı dolur; GET-in vəziyyət dəyişməsi CSRF-ə açıqdır. Nəzarət: heç bir GET sətir dəyişmir
(oxundu yalnız `POST …/read`); `read` şərtlidir (`WHERE last_read_id < ?`), dəyişiklik yoxdursa `total_changes`
artmır; yeni mesaj yoxdursa sorğunun cavabı bir indeksli sorğudur; mesajlaşma marşrutlarında `slow=True` və gözləmə
yoxdur. Test: `store.take` izi ilə: `GET` marşrutlarında `INSERT/UPDATE/DELETE` yoxdur; eyni `read` ikinci dəfə
`events`-ə sətir əlavə etmir; boş sorğu ≤ 3 sorğu icra edir.

**MSA-51 (P0, B1). Sorğu və axtarış həddi yaddaşdadır.**
Təhdid: müştəri saniyədə 100 sorğu göndərir; adlı limit (`rate_hits`) hər sorğuda yazı tranzaksiyası açardı.
Nəzarət: `msg_poll` 120/dəq və `msg_search` 30/dəq adsız `RateLimiter` (proses yaddaşı, yazısız); axtarış: ≤ 100
simvol, ≤ 5 termin, termin ≥ 2 simvol, ≤ 30 nəticə, yalnız çağıranın bugünkü söhbətləri; `GET /people`: ≥ 2 simvol,
≤ 20 nəticə, yalnız ad və fənn/qrup (e-poçt, telefon, şəkil yoxdur), `msg_people` 30/dəq. Test: 121-ci sorğu 429 və
`rate_hits`-də `msg_poll` sətri yoxdur; `people` cavabının açarları sabitdir; plan testində skan yoxdur.

**MSA-52 (P0, B1). Yükləmə mövcud qapılardan keçir.**
Təhdid: mesaj yükləməsi sinif işinin qoruyucularını (SA-10..17, SA-60) keçir, kvota ikiləşir. Nəzarət:
`POST /api/messaging/files` `Upload(...)` ilə: `_admit` ekvivalenti (ad, ölçü, `LIMITS["upload"]`, `msg_upload_mb`,
`disk_ok`, adminin `uploads` açarı və `tenant.messaging.enabled`), məzmun yoxlaması axında; tələbə kvotası 100 MB/gün,
heyət 300 MB/gün; `keep_upload(purpose=…)` yalnız kodun verdiyi sabitdir (sorğudan oxunmur). Test: `uploads = false`
və ya `enabled = false` olanda 503 və gövdə oxunmur; kvotadan sonra 429; `?purpose=submission` sorğu parametri heç
nə dəyişmir.

## 3. Qəbul olunan qalıq risklər

- Baza və fayl sisteminə çıxışı olan şəxs mesajları oxuya bilər (şifrələmə yoxdur): bütün portalın modelidir; MSA-34
  bunu istifadəçiyə deyir, MSA-16 qanuni yolu auditli edir.
- Oğurlanmış tələbə sessiyası sahibinin yazışmasını oxuyur: sessiya limitləri mövcuddur; tələbəyə ikinci amil yoxdur.
- Mesaj id-ləri ardıcıldır: üzv ümumi mesaj sürətini təxmin edə bilər. Zərəri azdır, dəyişdirilmir.
- Yeni üzv kanalın əvvəlki tarixçəsini görür (Teams və Classroom da belədir).
- Xarici `https` keçidinə klik oxucunun ünvanını həmin sayta göstərir (`noreferrer` qalır).
- Demo rejimi: hər kəs istənilən rola girir; Cloudflare tuneli (Windows demo) trafiki açıq görür. Prod-a aid deyil.
- İmtahan zamanı portaldan kənar kanallar (telefon) bu proqramın əhatəsində deyil.

## 4. Paketlərə görə

| Paket | Düzəlişlər |
|---|---|
| B1 | MSA-01..08, 15, 31 (server), 32, 33, 50, 51, 52 |
| B2 | MSA-09..14, 16..24, 34..37 |
| B3 | MSA-40..44 |
| B4 | MSA-30, 31 (ekran) |
| B5 | sənəd yoxlaması (MSA-34), yük ssenarisində dublikat 0 (MSA-08), plan testləri (MSA-09, 50, 51) |

Planın §5-dəki «təhlükəsizlik baxışı» B2-dən sonra bu siyahını id-id təkzib etməyə çalışır; hər MSA üçün adı çəkilən
test yaşıl olmadan paket bağlanmır.

## 5. Yoxlanmayıb

- Heç bir düzəliş hələ qurulmayıb: kod yoxdur, testlər yazılmayıb. Sübutlar yalnız mövcud koda aiddir (§0).
- `exam.service.taking`-in sorğu planı universitet datasında ölçülməyib (MSA-09).
- Web Push şifrələməsinin özü (`core/webpush.py`) yenidən yoxlanmayıb: Task 50-nin baxışına etibar olunub.
- `tools/i18n.py`, a11y və yük ölçüləri bu baxışın işi deyil.
