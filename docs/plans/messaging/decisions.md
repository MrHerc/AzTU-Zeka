# Messaging (Task 52): qərarlar və axının strukturu

Mənbə: classroom qərarları (`docs/plans/classroom/decisions.md`), `modules/classwork` (şəxsi şərh zənciri, `filecheck.py`, `scope`), `modules/comms` (`wants_*`, sakit saatlar, `PUSH_TITLE`), `identity/repo.INVENTORY`, `periodic.retention_purge`. Real təcrübə: Teams for Education, Google Classroom, Canvas Inbox, Moodle messaging, FERPA/GDPR (məlumatın minimumu, məqsədlə bağlılıq), uşaq və tələbə mühafizəsi (safeguarding).

## 1. Qərarlar (hər biri bir cümlə səbəblə)

1. **Tələbə↔müəllim 1:1: var.** Yalnız ortaq tədris əhatəsində: müəllimin `unit_scope`-undakı tələbə (`classwork.service.scope`). Səbəb: Canvas/Moodle belə edir; əhatədən kənar müəllimə yazmaq spam və mühafizə riskidir.
2. **Kim başlada bilər.** Tələbə yalnız onu hazırda öyrədən müəllimə; müəllim yalnız öz əhatəsindəki tələbəyə. Qeydiyyatı bitəndən sonra söhbət oxunur, yenisi yazıla bilmir. Səbəb: əhatə datası artıq S1-də var, yeni qayda yoxdur.
3. **Tələbə↔tələbə şəxsi mesaj: yoxdur.** Səbəb: Google Classroom və Teams for Education tələbələr arası DM-i defolt bağlayır (təhqir, təzyiq, imtahan sızması); tələbələr klub mesajı və forumla danışır, moderasiyasız şəxsi kanal açılmır.
4. **Heyət↔heyət: var.** Dekanlıq və kafedra müdiri öz əhatəsindəki müəllimlə (fakültə/kafedra), müəllim müəllimlə eyni fənndə. Admin akademik mesaj görmür və yazmır (admin akademik rol tutmur, `0496`). Səbəb: rəsmi yazışma əhatəyə görədir.
5. **Qrup kanalı (class channel).** Kanal = fənn × qrup hədəfi (`class_post_targets` kimi). Müəllim yazır; «cavablara icazə» kanal ayarıdır (defolt: söndürülü, yalnız elan). Tələbə cavabı kanalda hamıya görünür, buna görə yalnız müəllim açanda mümkündür. Səbəb: Classroom elan modeli (qərar 21), moderasiya yükü müəllimdədir.
6. **Kanalın üzvləri** qrup/yarımqrup hədəfinə düşən aktiv qeydiyyatlı tələbələr və əhatəsi o qrupu örtən müəllimlərdir; üzvlük hər oxunuşda canlı hesablanır (üzv cədvəli yoxdur), qeydiyyat bitəndə giriş kəsilir. Səbəb: sinxronizasiya xətası olmur, miqyasda ucuzdur.
7. **Mesaj mətni.** Təhlükəsiz Markdown alt çoxluğu (qalın, kursiv, kod, siyahı, `https` keçid; HTML və şəkil yox), 4000 simvol. Mesaj tələbəyə heç vaxt baldan və rəydən danışmır: bu `classwork` yolundadır, burada yox. Səbəb: mövcud `core.js` Markdown renderi + `html` şablonu XSS-i bağlayır.
8. **Qoşma.** Yalnız `classwork.filecheck` ilə (1 mesaja 5 fayl, hər biri 25 MB), `Content-Disposition: attachment`, etiket «yoxlanılmayıb», ayrıca `/api/messaging/files/{id}` (üzv yoxlaması), `/api/files`-dan yox. Səbəb: eyni yoxlama, yeni təhlükə səthi yoxdur.
9. **Redaktə/silmə.** Müəllif 15 dəqiqə ərzində redaktə edir («redaktə olunub» işarəsi, köhnə mətn saxlanılmır); silmək müəllifin öz mesajında istənilən vaxt, amma yer «silinib» qalır (mətn və fayl silinir). Hesabat verilmiş mesaj silinsə də moderasiya üçün 30 gün dondurulmuş surət qalır. Səbəb: Teams/Slack praktikası; sübut itirilməsin deyə hesabat surəti.
10. **Oxundu qəbzi: yalnız 1:1** (`last_read_id`, «oxundu» yalnız qarşı tərəfə). Kanalda qəbz yoxdur, müəllim kimin oxuduğunu görmür. Səbəb: Teams 1:1-də göstərir, kanalda göstərmir (nəzarət hissi və məxfilik).
11. **Qeyd (@mention) kanalda:** `@ad` yalnız kanal üzvünə; qeyd olunan bildiriş alır (sakit/susdurulmuş kanalda da tətbiqdaxili). Səbəb: Teams/Classroom.
12. **Axtarış** yalnız öz söhbətlərində, `LIKE` yox, FTS5 yoxsa tokenli indeks: həm 1:1, həm kanal; üzvlük şərti SQL-dədir. Səbəb: başqasının mesajı heç vaxt nəticəyə düşməsin.
13. **Bildiriş.** Yeni mesaj: tətbiqdaxili (həmişə), push (defolt açıq), e-poçt yalnız gündəlik xülasə (defolt söndürülü, istifadəçi açır). Push yükü: «Yeni mesaj» + göndərənin adı yox, mətn heç vaxt (SA-28); başlıq `PUSH_TITLE`-ə daxil deyil, növ adıdır. Sakit saatlar comms-un mövcud qaydasıdır. Səbəb: kilid ekranı məxfiliyi.
14. **Bildirişin yığılması.** Eyni söhbətdə oxunmamış varsa yeni bildiriş yaranmır, say artır (bir söhbət = bir bildiriş sətri). Səbəb: 40 mesaj = 40 push olmasın.
15. **Ofis saatları.** Müəllim slot dərc edir (tarix, vaxt, müddət 10–60 dəq, yer və ya `https` onlayn keçid, tutum 1–10, həftəlik təkrar istəyə görə). Tələbə yalnız öz müəllimlərinin slotunu götürür, ən çox 2 aktiv rezerv, slot başlamazdan 2 saat əvvələ qədər ləğv edir. Müəllim qəbul etməli deyil (avtomatik təsdiq), amma ləğv edə bilər (səbəb bildirilir). Səbəb: Calendly/Canvas Scheduler praktikası.
16. **Ofis saatı xatırlatması:** 24 saat və 1 saat əvvəl, yalnız aktiv rezerve (`reminders_sent`, comms əsasında), sakit saatda tez çəkilir. Dekanlıq və kafedra yalnız slot sayını və doluluq faizini görür; kimin kimlə görüşdüyünü və mövzunu görmür. Səbəb: mövzu şəxsi ola bilər.
17. **Şikayət.** Hər üzv istənilən mesajı şikayət edir (səbəb: təhqir, spam, təhdid, uyğunsuz, digər + qeyd). Şikayət anında həmin mesaj və ətrafındakı 5 mesaj dondurulur (şikayətçi, müəllif və kontekst). Səbəb: sübut və minimum məlumat.
18. **Susdurma (mute).** Hər istifadəçi söhbət və kanalı susdurur (bildiriş gəlmir, söhbət görünür). Səbəb: Teams/Slack standartı.
19. **Kanalda moderasiya.** Kanalın müəllimi başqasının mesajını gizlədir (silmir: «müəllim gizlətdi» yazılır, müəllif görür), tələbəni kanalda 7 günə susdurur (yazma yox, oxuma var), cavabları bağlayır. Müəllim 1:1-də qarşı tərəfin mesajına toxunmur. Səbəb: sinif sahibi müəllimdir, 1:1 ikitərəflidir.
20. **Sui-istifadə limitləri** (`LIMITS`, DB-də): söhbət başlatma 20/saat, mesaj 30/dəq və 600/gün, şikayət 10/saat; tələbə cavab verilməmiş 1:1 söhbətdə ardıcıl 5 mesajdan çox yazmır; təkrar eyni mətn 3 dəfədən çox rədd. Aşan 429 + audit `refused` (I-28, `TRACED_WRITES`).
21. **Moderasiya növbəsi.** Akademik ofis (universitet-geniş əhatə) yalnız **şikayət olunmuş** mesajları və dondurulmuş kontekstini görür; ümumi söhbət oxunmur. Hər açma: məcburi səbəb (≥10 simvol), `audit` sətri `messaging_review`, ikinci addımda qərar (əsassız, xəbərdarlıq, kanaldan susdurma 7/30 gün, insidentə qaldır). Müəllimin əleyhinə şikayət də akademik ofisə gedir (müəllim öz şikayətinə baxmır). Admin növbəni görmür, yalnız statistik say. Səbəb: GDPR minimumu, FERPA «legitimate educational interest», hər giriş izlənir.
22. **Qərar bildirişi:** şikayətçiyə «baxıldı» (nəticə mətni yox), müəllifə yalnız tədbir olduqda. Səbəb: məxfilik və qisas riski.
23. **Saxlama.** Universitet ayarı `messaging_keep_days` (defolt 730, 90–3650); `retention.purge` daha köhnə mesajı, qoşma baytını və bağlanmış şikayəti silir; açıq şikayətin dondurulmuş surəti yoxlanana qədər qalır. Səbəb: Task 40 modeli.
24. **İxrac və silmə.** Şəxsin ixracına öz mesajları (göndərilən + aldığı söhbətlərin yalnız öz hissəsi deyil, tam söhbət: iki tərəflidir, qarşı tərəfin adı qalır), rezervləri, şikayətləri daxildir. Silmə (`INVENTORY`): öz mesajları **anonimləşdirilir** (müəllif «silinmiş istifadəçi», mətn qalır, çünki qarşı tərəfin qeydidir), rezerv, mute və oxu göstəricisi silinir. Səbəb: GDPR md. 17(3) və qarşı tərəfin hüququ.
25. **Real vaxt: qısa sorğu (poll).** Açıq söhbət 5 s, siyahı və nişan 30 s; `GET .../unread` tək sorğu, `since=<id>` ilə yalnız yenilər; long-poll yoxdur (handler slotu tutar), websocket yoxdur. Səbəb: 2 handler qapısı + `ZEKA_QUEUE_WAIT`.
26. **Miqyas.** Oxunmamış say `conversation_members.last_read_id` və `conversations.last_id`-dən (mesaj sətrinə baxmadan) hesablanır; kanal üçün `members` yoxdur, ona görə `channel_reads(user_id, channel_id, last_read_id)` var. Siyahı: indeks `(user_id, last_at DESC)`, səhifə 30. Nişan bir sorğu. Səbəb: `test_query_plans` skan qadağası.
27. **Rollar.** Gələn qutusu: tələbə, müəllim, dekanlıq, kafedra müdiri. `leader` və `admin` üçün yoxdur (leader məcmu göstərici görür). Ofis saatları: müəllim yaradır, tələbə götürür.
28. **Demo.** Demo mətnləri `content/messaging.json`, `store.seed_messaging` ledger genesisdən sonra, deterministik.
29. **AI tutor, forum, klub mesajları, şəxsi şərh zənciri dəyişmir.** Şərh zənciri tapşırığa bağlı qalır; gələn qutusunda ayrıca «Tapşırıq şərhləri» bölməsi yoxdur (təkrar yolu bir mesaj iki yerdə olmasın). Səbəb: sahiblik aydın qalır.

## 2. Aktorlar və əhatə

| Aktor | Edə bilər | Əhatə |
|---|---|---|
| Tələbə | 1:1 başlatmaq (öz müəllimi), kanalı oxumaq, icazə varsa cavab, slot götürmək/ləğv, şikayət, mute | aktiv qeydiyyatlı fənn və qrup |
| Müəllim | 1:1, kanal yaratmaq/yazmaq/moderasiya, slot dərc/ləğv, şikayət | `unit_scope` qrupları |
| Dekanlıq / kafedra | heyət söhbəti, slot statistikası | fakültə / kafedra |
| Akademik ofis | yalnız şikayət növbəsi | universitet (və ya qrant) |
| Admin, leader | yoxdur (admin: yalnız say) | yoxdur |

Hər id-li handler üçün açıq köməkçi (`_conv_for`, `_channel_for`, `_slot_for`); əhatədən kənar id mövcud olmayan kimi 404 (bayt-bayt eyni). Marşrutlar `matrix.json`-a, yazı marşrutları `TRACED_WRITES`-a daxildir.

## 3. Vəziyyətlər və keçidlər

**Söhbət** `open` → `closed` (üzvlük bitdi; yalnız oxunur) → silinir (saxlama). Yeni söhbəti yalnız əhatə yoxlaması keçən başlada bilir; mövcud olan eyni cüt üçün təkrar açılmır (`UNIQUE(low,high,kind)`).
**Kanal** `open` ↔ `announce_only` (cavablar bağlı) → `archived` (fənn bağlanır; oxunur).
**Mesaj** `visible` → `edited` (15 dəq) → `deleted`; `visible` → `hidden` (kanal müəllimi) ; hesabat olanda `frozen_copy`.
**Şikayət** `open` → `reviewing` (səbəblə açılıb, audit) → `closed` (əsassız | xəbərdarlıq | susdurma | insident). Yalnız irəli; bağlanmış şikayət dəyişmir.
**Slot** `open` → `full` → `past`; `cancelled` (müəllim, səbəblə). **Rezerv** `booked` → `cancelled` (tələbə ≥2 saat, yoxsa müəllim) → `done`.

## 4. Yoxlanır və bloklanır

- Əhatə hər yazıda və hər oxunuşda canlı (qeydiyyat, qrup, `users.status`); donmuş/blok olunmuş hesab yazmır.
- Qoşma `filecheck`; mətn uzunluq və Markdown süzgəci; keçid yalnız `https`; mention yalnız üzv.
- Limitlər (qərar 20), təkrar mətn, ardıcıl cavabsız mesaj, susdurulmuş tələbə.
- Moderasiya oxunuşu səbəbsiz 400; audit hər açmada; müəllif öz şikayətini qiymətləndirmir.
- Prod-da heç bir marşrut `stepup` tələb etmir (akademik yazı deyil); şikayət qərarı «insident» addımı ikinci amil istəyir.
- Admin heç bir mesaj marşrutuna çıxmır (matrisdə `roles` siyahısında yoxdur).

## 5. Kim nə vaxt xəbər alır

| Hadisə | Kim | Kanal |
|---|---|---|
| Yeni 1:1/kanal mesajı | qarşı tərəf / üzvlər (susdurulmayan) | tətbiqdaxili + push (mətnsiz), e-poçt xülasəsi (istəyə görə) |
| @mention | qeyd olunan | tətbiqdaxili + push, susdurulmuşda da tətbiqdaxili |
| Slot götürüldü / ləğv | müəllim / tələbə | tətbiqdaxili + push |
| Slot xatırlatması | tələbə və müəllim, 24 s və 1 s | push, sakit saatda tez çəkilir |
| Şikayət açıldı | akademik ofis (növbə sayğacı) | tətbiqdaxili |
| Qərar | şikayətçi («baxıldı»); tədbir varsa müəllif | tətbiqdaxili |

## 6. Koda uyğunluq (qurula bilərlik)

- Yeni `modules/messaging/{domain,service,repo,routes}.py`; domain I/O-suz (Markdown süzgəci, limit qaydaları, vəziyyət keçidləri). Digər modullara yalnız `service.py` ilə: `classwork.service.scope`/`covers` və `filecheck`, `comms` (`store.notify` + push), `identity` (hesab statusu), `journal.unit_scope`.
- Miqrasiya `0520`–`0529`: `conversations`, `conversation_members`, `messages`, `channels`, `channel_reads`, `message_files`, `message_reports`, `message_mutes`, `office_slots`, `office_bookings`; indekslər `(conversation_id, id)`, `(user_id, last_at)`, `(slot_id)`, `(status, created_at)` hesabat üçün.
- Job: `messaging.remind` (ofis saatı), `messaging.digest` (gündəlik e-poçt); `periodic.retention_purge`-ə `messaging.purge` əlavə olunur; `INVENTORY` və `docs/privacy/data-inventory.md` eyni anda yenilənir.
- Frontend: `frontend/js/inbox.js`, `office-hours.js`, `m-messaging.css`; `shell.js NAV` hər rol üçün «Mesajlar» (tələbə, müəllim, dekanlıq, kafedra, akademik ofis növbəsi ayrıca «Şikayətlər»); nişan `/api/messaging/unread` ilə; `SCREENS` a11y siyahısına; mətn `i18n/en|ru/messaging-*.json`.
- Mövcud forum, şəxsi tutor suallar, şərh zənciri və klub mesajları toxunulmazdır.

## 7. Açıq qalan sahibə aid

Yoxdur. Qərar 21-də moderasiya növbəsini akademik ofis aparır; universitet ayrıca «mühafizə koordinatoru» rolu istəsə, bu, `perm` ilə əlavə olunur (kod dəyişmir).
