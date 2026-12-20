# Program «integrity» (Task 49): təhlükəsizlik düzəlişləri

Tarix: 2026-12-17. Əsas: `final-plan.md` (`62dc46f`). Bu sənəd planın təhdid modelidir. Hər bənd planı dəyişir və məcburidir: dəstin sahibi onu öz işinin qəbul meyarı sayır. Plan ilə fərq olan yerdə bu sənəd əsasdır.

Üsul: kod oxundu; şübhəli üç nöqtə `HEAD` surətində demo serverdə (port 5420) canlı sübut olundu (✔). Qalanı kodun oxunması ilə.

## 0. Canlı sübutlar

| # | Nə edildi | Nəticə |
|---|---|---|
| ✔1 | Tək admin: `PUT /api/directory/users/3 {"role":"academic_office","email":"attacker@example.org"}` | 200. Müəllim bütün universitet əhatəli tədris hissəsi oldu, e-poçtu dəyişdi. İz: bir `directory_update` audit sətri. Planın iki adminli axını bu yolu tutmur (SA-01) |
| ✔2 | Müəllim sessiyası, parol və kod soruşulmadan: `POST /api/auth/mfa/enroll` | 200, yeni TOTP sirri. TOTP-siz hesabın oğurlanmış sessiyası öz TOTP-sini qoşur, sonra step-up keçir (SA-21) |
| ✔3 | Demo baza: `enrollments.group_id` | 720 sətrin 720-si `NULL`. Planın «fənn × qrup» cədvəli `enrollments.group_id` ilə qurula bilməz (SA-14) |

## 1. Təhdid modeli: kim nəyi oxuya və dəyişə bilər (plandan sonra)

| Aktor | Plandan sonra qalan yol | Bənd |
|---|---|---|
| Tələbə | Yazma yoxdur. Dəftərdə başqasının hadisəsi, qaralama balı, aktorun IP-si | SA-18 |
| Başqa qrupun seminar müəllimi | Dəftər və düzəliş siyahısı fənn üzrə süzülsə, başqa qrupun sətirləri | SA-18 |
| Müəllim | Cədvəli heç vaxt təhvil vermir: bal açıq qalır (V3-ün qalığı) | SA-15 |
| Kafedra müdiri | `_writable` düzəliş hüququ olana bütün tələbələri verir: bal xanasını birbaşa yazır | SA-04 |
| Başqa fakültənin dekanlığı | Yeni id-li marşrutlar; əmrin skan faylı | SA-17, SA-18 |
| Tədris hissəsi | Öz əməlinin xəbərdarlığını özü qəbul edir; saxta əmr daxil edir | SA-16, SA-27 |
| Tək admin | Əsas rolu, e-poçtu, kafedranı dəyişir; yazan rolu verir; e-poçtu dəyişib linki özünə alır; xəbərdarlıq alıcısını deaktiv edir | SA-01, SA-02, SA-03, SA-27 |
| Baza və ya fayl girişi olan | Zənciri silib yenidən başladır (baza hadisəsi hər şeyi «təmiz» edir); son hadisələri kəsir; triggeri eyni adla boşaldır; kilidi silir | SA-06, SA-07, SA-09, SA-10 |
| Oğurlanmış sessiya | Yarım sessiya ilə step-up; TOTP qoşma; 6 rəqəmin sınanması; 5 dəqiqəlik pəncərə | SA-20, SA-21, SA-22, SA-24 |
| XSS | Səbəb, qeyd, əmr mövzusu, xəbərdarlıq mətni yeni ekranlarda; step-up pəncərəsində əməl | SA-24 |
| CSRF | Girişsiz `forgot`/`reset` | SA-25 |
| Şəbəkədə dinləyən, e-poçt və push xidməti | Bildirişdə bal, ad, səbəb | SA-28 |
| Shell girişi olan operator | `--by` ilə istənilən adı yazır | SA-05 |

## 2. Düzəlişlər

Format: **Təhdid** → **Nəzarət** → **Test** → **Dəst**. P0 buraxılışı bloklayır.

### A. Adminin ayrılması

**SA-01 (P0) Əsas rol, e-poçt, kafedra tək adminlə dəyişir (✔1).**
- Təhdid: `directory/service.py:68-74`. Tək admin şərikin və ya yatmış hesabın `users.role`-unu `academic_office` edir (`legacy/common.py:273`: əsas rol = bütün universitet). `department_id` dəyişmək qrantsız kafedra müdirinin əhatəsini köçürür (`journal/repo.py:142-144`). E-poçtu dəyişmək parol linkini adminə gətirir.
- Nəzarət: işçi hesabında (hədəfin əsas rolu və ya qrantı işçi roludur, yaxud yeni rol işçi roludur) `role`, `email`, `department_id` və deaktivdən aktivə keçid birbaşa saxlanmır: 409 `second_admin_required`, `admin_requests` növləri `role_change`, `email_change`, `dept_change`, `reactivate`. E-poçt dəyişəndə köhnə ünvana həmişə bildiriş gedir. Tələbənin e-poçtunu admin dəyişir, amma: köhnə ünvana bildiriş; açıq imtahanın siyahısındadırsa 409 (N7 ilə eyni); saatda ≥ 10 xəbərdarlıq; dəyişiklikdən sonra 24 saat `forgot` linki yeni ünvana getmir.
- Test: tək admin `PUT /api/directory/users/{id}` ilə işçinin rolunu, e-poçtunu, kafedrasını dəyişə bilmir (409, baza dəyişmir); iki adminlə keçir; köhnə ünvana outbox sətri var.
- Dəst: B3 (I-17).

**SA-02 (P0) Yazan rolun qrantı və rolların uyğunsuzluğu.**
- Təhdid: `identity/routes.py:196-213`. Tək admin şərikə `office` + `academic_office` verir (✔: `office` qrantı 200). Plan yalnız xəbərdarlıq və step-up deyir. Admin rolunu daşıyan hesaba akademik rol verilsə «texniki rol» qərarı pozulur.
- Nəzarət: `dept_head`, `office`, `academic_office`, `admin`, `proctor` qrantı `admin_requests` (`role_grant`) ilə, iki adminlə. Uyğunsuzluq: `admin` (əsas və ya qrant) daşıyan hesab `teacher`, `dept_head`, `office`, `academic_office` daşımır və əksinə: marşrutda 409 və `0496`-da trigger (`role_grants` INSERT, `users.role` UPDATE). Mövcud belə hesablar `manage.py status`-da sayla görünür və yazan rolda işləmir.
- Test: hər uyğunsuz cüt 409; birbaşa SQL `ABORT`; tək adminlə yazan rol qrantı 409.
- Dəst: B1 (I-06, trigger), B3 (I-17, sorğu).

**SA-03 (P0) İki adminli axının özü.**
- Təhdid: A hədəfin e-poçtunu özünə dəyişir, sonra müvəqqəti parol istəyir; B təsdiqləyir, link A-ya gedir. A sorğu açandan sonra hədəfi dəyişir. İki təsdiq eyni anda gəlir. İki admin olanda hədəf öz sorğusunu təsdiqləyir.
- Nəzarət: təsdiqləyən ≠ sorğu verən ≠ hədəf. Sorğu yaranarkən hədəfin vəziyyəti (e-poçt, rol, status) `payload`-da dondurulur; təsdiq anında fərq varsa 409. Təsdiq ekranı çatdırılma ünvanını və son 7 gündə e-poçtun kim tərəfindən dəyişdiyini göstərir; son 7 gündə dəyişmiş ünvana link getmir (yeni ünvan əvvəlcə `email_change` ilə təsdiqlənir). Status keçidi `BEGIN IMMEDIATE` içində şərtli `UPDATE … WHERE status='pending'` ilə: yalnız biri keçir. Rədd və vaxtı keçmə də audit və xəbərdarlıqdır. Link 256 bit, bazada yalnız hash, 24 saat, birdəfəlik.
- Test: A=B 403; B=hədəf 403; sorğudan sonra e-poçt dəyişib: 409; iki paralel təsdiq: bir tətbiq, bir 409.
- Dəst: B3 (I-17).

**SA-04 (P0) Kafedra müdiri bal xanasını birbaşa yazır.**
- Təhdid: `journal/service.py:226-230`: düzəliş hüququ olan bütün tələbələrin yazıçısıdır. Plan `journal.correct`-i kafedra müdirində saxlayır (I-04), `decisions.md` B1 isə ona yalnız oxu və sorğu verir. Ziddiyyət koda V3-ün bir yolunu qaytarır.
- Nəzarət: `journal.correct` yalnız davamiyyətin 48 saatdan sonrakı düzəlişinə və açılış saatına aiddir. Bal xanasına (qaralama, dərc, dəyişiklik) yalnız vahidin müəllimi yazır. Kafedra müdiri bağlanmış sətir üçün sorğu açır.
- Test: kafedra müdiri öz kafedrasının fənnində `PUT …/grades` 403; davamiyyət düzəlişi 200 və hadisə.
- Dəst: B1 (I-04).

**SA-05 (P1) CLI-də `--by`.**
- Təhdid: shell girişi olan şəxs `--by` ilə istənilən adı yazır; hadisədə həmin ad qalır.
- Nəzarət: `import`, `integrity-check`, bərpa əmrləri hadisəyə OS istifadəçisini (`SUDO_USER` və ya `getpass.getuser()`) və host adını da yazır. Prod-da `--by` aktiv, universitet əhatəli `academic_office` olmalıdır. Hər yazan idxal (yalnız üzərinə yazan yox) xəbərdarlıq verir.
- Test: `--by` tələbə və ya admin: çıxış ≠ 0, heç nə yazılmır; hadisədə `os_user` var.
- Dəst: B2 (I-16).

### B. Zəncir və sübut

**SA-06 (P0, kritik) İlkin baza saxtakarlığı yuyur.**
- Təhdid: I-03 «hadisəsi olmayan hər xana üçün `baseline`» hər başlanğıcda işləyir. Baza girişi olan şəxs triggeri silir, balı dəyişir, `grade_events`-i boşaldır (və ya yalnız yeni sətir əlavə edir) və serveri yenidən başladır: sistem özü saxta vəziyyəti imzalayır. Yoxlama 3 heç nə tapmır.
- Nəzarət: baza hadisəsi ömürdə bir dəfə yazılır: yalnız `grade_events` boşdur **və** `integrity_roots` boşdur **və** kənar qovluqda kök yoxdur. İlk hadisə `genesis`-dir: hər cədvəlin sətir sayı və vəziyyətin SHA-256-sı; onun kökü dərhal kənara gedir. Sonrakı başlanğıc heç vaxt baza hadisəsi yazmır: hadisəsiz sətir yoxlama 3-ün tapıntısıdır. Zəncir boş, kök isə varsa: prod-da yazan marşrutlar 503, kritik xəbərdarlıq (təhlükəsizlik əlaqəsi, leader). Miqrasiya idxalı (Task 38) `journal.service`-dən keçdiyi üçün `import` hadisəsi verir, baza hadisəsi yox.
- Test: (a) bal SQL ilə dəyişir, server yenidən başlayır: yeni hadisə yoxdur, `integrity-check` 1; (b) `grade_events` boşaldılır, başlanğıc: baza hadisəsi yazılmır, yazma 503, xəbərdarlıq var; (c) təmiz ilk başlanğıc: `genesis` + kök.
- Dəst: B1 (I-03).

**SA-07 (P0) Zəncirin quyruğu gündəlik köklər arasında kəsilir.**
- Təhdid: MAC zənciri sondan silinməni göstərmir. Triggeri silən şəxs son N hadisəni və balı geri qaytarır; növbəti kökə qədər (24 saata qədər) iz yoxdur.
- Nəzarət: `audit.export` işi (30 s) hər dəstədə kənar JSONL-ə zəncirin başını (`seq`, `mac`) yazır. Bağlama, düzəlişin tətbiqi, semestrin bağlanması və `genesis` ayrıca kök verir (kənar fayl + outbox). Yoxlama 2 bütün lövbərləri (gündəlik köklər və 30 saniyəlik başlar) zəncirlə tutuşdurur. Müddət həddi sənəddə yazılır: aşkarlanmayan pəncərə ≤ 30 s + işin gecikməsi.
- Test: 3 hadisə yazılır, iş işləyir, triggerlər silinir, son 3 hadisə və bal geri qaytarılır: yoxlama 2 «lövbər zəncirdə yoxdur» verir.
- Dəst: B4 (I-25, I-26).

**SA-08 (P0) MAC-ın əhatəsi və açar.**
- Təhdid: MAC-a girməyən sütun (`seq`, `at`, `kid`, `actor_role`, `ref`) izsiz dəyişir; eyni `prev` ilə iki sətir zənciri haçalayır; `float` mətni fərqli çıxır; zəif açar.
- Nəzarət: MAC bütün sütunları əhatə edir, `seq`, `at`, `kid`, `prev` daxil. `UNIQUE(prev)`. Ballar kanonik mətndir (onluq sətir, `float` yox). Açar ≥ 32 təsadüfi bayt; qısa və ya təkrarlanan açarla prod başlamır. Demo açarı fayl başlığı ilə nişanlıdır, prod onu qəbul etmir. Açar heç bir loqa, `status` çıxışına, `/api/admin/status`-a, traceback-ə və backupa düşmür; fork-dan əvvəl oxunur. Naməlum `kid` tapıntıdır. Müqayisə `hmac.compare_digest` ilə.
- Test: hər sütun üçün parametrli: dəyər dəyişir → yoxlama 1 həmin `seq`-i göstərir; eyni `prev` ilə ikinci INSERT `IntegrityError`; qızıl MAC 3.10–3.13; 16 baytlıq açarla alt proses çıxışı ≠ 0.
- Dəst: B1 (I-01, I-02).

**SA-09 (P0) Trigger adla yox, mətnlə yoxlanır; yeni cədvəllər də qorunur.**
- Təhdid: trigger eyni adla, `WHEN 0` şərti ilə yenidən yaradılır: «trigger yerindədir» yoxlaması keçir. `grade_locks`, `grade_statement_rows`, `integrity_roots`, `academic_orders`, `grade_corrections`, `integrity_alerts` adi cədvəllərdir.
- Nəzarət: yoxlama 1 gözlənilən hər triggerin və qorunan cədvəlin `sqlite_master.sql` mətninin SHA-256-sını kodda sabitlə tutuşdurur. Append-only triggerlər: `integrity_roots`, `grade_statement_rows` (heç vaxt), `academic_orders` (istifadədən sonra dəyişmir, silinmir), `grade_corrections` (son vəziyyətdən çıxış yoxdur, silinmir), `integrity_alerts` (silinmir; yalnız `ack_*` və `count`, `ack` bir dəfə), `admin_requests` (silinmir).
- Test: triggeri eyni adla boş şərtlə əvəz et → tapıntı; hər cədvəl üçün qadağan yazı `ABORT`.
- Dəst: B2 (0491), B4 (I-24).

**SA-10 (P0) Kilidin silinməsi.**
- Təhdid: plan düzəliş üçün kilidi «eyni tranzaksiyada açıb-bağlayır»: yəni `DELETE FROM grade_locks` tətbiqin adi əməlidir. Gələcək kod səhvi və ya SQL girişi kilidi səssiz açır.
- Nəzarət: `grade_locks` üzərində DELETE triggeri: yalnız həmin (tələbə, fənn) üçün `office_ok` vəziyyətində düzəliş və ya açıq təkrar imtahan vərəqi varsa keçir, əks halda `ABORT`. Kilidin açılıb-bağlanması `unlock`/`lock` hadisələridir. Yoxlama 3 bağlı cədvəlin hər sətri üçün kilidin varlığını yoxlayır.
- Test: birbaşa `DELETE FROM grade_locks` `ABORT`; `apply_correction` keçir və iki hadisə verir; kilidi olmayan bağlı sətir tapıntıdır.
- Dəst: B2 (I-11, I-14), B4 (I-24).

**SA-11 (P0) IP daimi zəncirə yazılmır.**
- Təhdid: plan `grade_events.ip` yazır. Zəncir həmişə saxlanır və MAC-a görə dəyişmir: IP-nin saxlama müddəti və silinməsi (Task 40) mümkün olmur.
- Nəzarət: `grade_events` `request_id`, sessiya izi və aktiv rolu daşıyır; IP və brauzer yalnız `audit`-dədir (saxlama müddəti ilə) və kənar ixracda. Dəftər ekranı IP-ni `request_id` ilə audit-dən oxuyur, yalnız `integrity.read` üçün.
- Test: `grade_events`-də `ip` sütunu yoxdur; `test_privacy.py`; dəftərdə müəllim və dekanlıq cavabında `ip` açarı yoxdur.
- Dəst: B1 (I-02, I-08).

**SA-12 (P1) Backupdan bərpa.**
- Təhdid: qanuni bərpadan sonra zəncir kənar köklərdən qısadır: yoxlama 2 həmişə qırmızıdır və ya, susdurulsa, saxtakarlıq «bərpa» adı ilə gizlənir.
- Nəzarət: bərpadan sonra ilk hadisə `restore`-dur (`manage.py integrity-restore --by U --reason`): itən aralığın son kənar lövbərini daşıyır. Yoxlama 2 bu aralığı «bərpa, tarix, kim» kimi ayrıca göstərir, təmiz saymır; xəbərdarlıq tədris hissəsi, leader və təhlükəsizlik əlaqəsinə. `restore` hadisəsi olmadan qısa zəncir kritikdir.
- Test: zəncir kəsilir, `integrity-restore` → çıxış 1 əvəzinə «bərpa» bəndi və xəbərdarlıq; əmrsiz kəsilmə kritik.
- Dəst: B4 (I-27).

**SA-13 (P0) Yoxlayıcının özü söndürülür.**
- Təhdid: `ZEKA_JOBS=0`, işin dayanması və ya SMTP-nin söndürülməsi ilə kök və yoxlama dayanır; heç kim bilmir.
- Nəzarət: `manage.py jobs check` (hostun cron-u, tətbiqsiz): son uğurlu `integrity.check` və ya kök 36 saatdan köhnədirsə, prod-da `ZEKA_JOBS=0`-dırsa, kənar qovluq və ya SMTP yoxdursa problem bildirir. Kök e-poçtu dəyişiklik olmayan gün də gedir: onun gəlməməsi alıcı üçün siqnaldır (runbook).
- Test: `clock` yamağı ilə 37 saat: `ops.check` problemi; dəyişiksiz gündə outbox sətri var.
- Dəst: B4 (I-25, I-27).

### C. Cədvəl, kilid, düzəliş

**SA-14 (P0) Cədvəlin qrupu haradan gəlir (✔3).**
- Təhdid: `enrollments.group_id` demo bazada həmişə `NULL`-dur. Qrupu olmayan və ya sonradan yazılan tələbə heç bir cədvələ düşmür: balı heç vaxt kilidlənmir (V3 qalır).
- Nəzarət: cədvəlin qrupu `COALESCE(enrollments.group_id, users.group_id)`; heç biri yoxdursa «fərdi» vərəq (`group_id = 0`), onu fənnin fakültəsinin dekanlığı bağlayır. Qrup bağlama anında sətirdə dondurulur. Bağlanmış (fənn, qrup, cəhd) üçün vərəqdə olmayan tələbəyə yazı 403: əvvəlcə əlavə vərəq açılır (təkrar imtahan mexanizmi ilə). Semestr yalnız hər aktiv qeydiyyat bir bağlı vərəqdədirsə bağlanır.
- Test: universitet dəstində vərəqlərin birləşməsi = aktiv qeydiyyatlar; qrupsuz tələbə «fərdi» vərəqdə kilidlənir; bağlamadan sonra yazılan tələbəyə yazı 403.
- Dəst: B2 (I-11, I-15).

**SA-15 (P0) Təhvil verilməyən cədvəl.**
- Təhdid: avto-bağlama yoxdur. Müəllim təhvil vermirsə dərc olunmuş bal illərlə səbəblə dəyişir (V3-ün qalığı); plan yalnız xatırladır.
- Nəzarət: semestrin son günü + 14 gündən sonra təhvil verilməmiş vərəqdə dərc olunmuş dəyər dəyişmir (403 `statement_overdue`); yol düzəliş axınıdır. Boş xananın ilk yazılışı və dərci, təhvil qalır və `after_close` xəbərdarlığı verir.
- Test: `clock` yamağı ilə +15 gün: dərc olunmuş balın dəyişməsi 403; boş xananın dərci 200 + xəbərdarlıq; təhvil 200.
- Dəst: B2 (I-11).

**SA-16 (P0) Düzəlişin bütövlüyü.**
- Təhdid: sorğudan sonra bal dəyişib, köhnə dəyər üzərindən tətbiq olunur; iki paralel təsdiq iki dəfə tətbiq edir; şəxs rol dəyişib iki addımı keçir; təsdiqləyən fənnin müəllimi və ya tələbənin özüdür; tədris hissəsi mövcud olmayan əmr daxil edir; bir əmr yüz düzəlişə əsas olur.
- Nəzarət: tətbiqdə cari dəyər sorğudakı `old`-a bərabər olmalıdır (əks halda 409 və sorğu `stale`). Keçidlər `BEGIN IMMEDIATE` + şərtli `UPDATE`. Şəxslər istifadəçi id-si ilə müqayisə olunur (rol yox): sorğu verən, dekanlıq təsdiqçisi, tədris hissəsi təsdiqçisi, əmri daxil edən arasında sorğu verən heç biri ilə üst-üstə düşmür; iki təsdiqçi fərqlidir; heç biri fənnin müəllimi və ya həmin tələbə deyil. Düzəlişdə işlənən əmrin skan faylı məcburidir (PDF/JPEG/PNG, mövcud magic-byte yoxlaması); faylın SHA-256-sı `correct` hadisəsinə yazılır; əmr istifadədən sonra dəyişmir. Bir əmr 5-dən çox düzəlişdə: `order_reuse` xəbərdarlığı.
- Test: hər üst-üstə düşmə 403; köhnəlmiş sorğu 409; iki paralel təsdiq bir hadisə; faylsız əmrlə sorğu 400; 6-cı istifadədə xəbərdarlıq.
- Dəst: B2 (I-14).

**SA-17 (P0) Əmrin skan faylı.**
- Təhdid: `legacy/r_core.py:300-317`: faylın qaydası sahib, müraciət və «office/admin + `serves`»-dir. Əmr faylı üçün qayda yoxdur: ya lazım olan oxuya bilmir, ya da əlavə qayda genişlənir. `file_id` başqasının faylını göstərə bilər (IDOR).
- Nəzarət: əmrə bağlanan fayl onu daxil edənin öz yükləməsi olmalıdır (əks halda 400). Oxu: universitet əhatəli tədris hissəsi; həmin əmrlə düzəlişin tərəfləri öz əhatəsində; `integrity.read`. Qalan hamıya 404. Oxu `audit_read`.
- Test: başqasının `file_id`-si 400; başqa fakültənin dekanlığı, başqa fənnin müəllimi, tələbə 404; tərəflər 200.
- Dəst: B2 (I-14).

**SA-18 (P0) Yeni id-li marşrutlar və dəftər.**
- Təhdid: cədvəl, düzəliş, əmr, xəbərdarlıq, admin sorğusu, sxem təklifi, dəftər süzgəci (tələbə, fənn) üzrə 403/404 fərqi və siyahı sızması.
- Nəzarət: əhatədən kənar id həmişə 404, mövcud olmayan id ilə eyni gövdə; siyahılar SQL-də əhatə ilə süzülür (sonradan yox). Dəftər: seminar müəllimi yalnız öz vahidinin tələbələri (S1, `scope_students`); dekanlıq öz fakültəsi; tələbə yalnız özünün dərc olunmuş dəyərlərinin hadisələri (qaralama heç vaxt), aktorun adı və səbəb var, IP, sessiya, `request_id` yoxdur. Dəftər və audit ekranının oxunması `audit_read`-dir. Step-up yoxlaması əhatə yoxlamasından sonra gəlirsə, əhatədən kənar id 404 verir, `step_up_required` yox.
- Test: `tests/security/test_grade_integrity.py`-də parametrli: (başqa fakültənin dekanlığı, başqa fənnin müəllimi, başqa qrupun seminar müəllimi, tələbə, admin) × hər yeni marşrut → 404/403/boş; mövcud olmayan id ilə bayt-bayt eyni cavab.
- Dəst: B2, B4; yekun B5 (I-28).

**SA-19 (P1) `/verify`.**
- Təhdid: «əvəz olunub» səhifəsi yeni sənədin doğrulama kodunu verir: köhnə kağızı tutan hər kəs yeni sənədi oxuyur.
- Nəzarət: səhifə yalnız yeni sənədin qeydiyyat nömrəsini və tarixini göstərir, kodu və keçidi yox. Cədvəl sənədinin açıq səhifəsi indiki sahələrdən artıq heç nə göstərmir.
- Test: əvəz olunmuş sənədin səhifəsində yeni `verify_code` yoxdur.
- Dəst: B2 (I-14).

### D. Step-up, sessiya, parol

**SA-20 (P0) Yarım sessiya ilə step-up.**
- Təhdid: `legacy/common.py:140,169`: `/api/auth/` yolu `mfa`, `enroll` və `must_change` sessiyalarına açıqdır. `/api/auth/step-up`, `/api/auth/reset` bu yola düşür.
- Nəzarət: step-up yalnız `scope='full'` sessiyada; `must_change`, `mfa`, `enroll` və `exam:*` sessiyası 403. `stepup_at` sessiya yenilənəndə, rol dəyişəndə, anomaliyada sıfırlanır.
- Test: hər yarım sessiya növü ilə `POST /api/auth/step-up` 403 və `stepup_at` boşdur.
- Dəst: B1 (I-09).

**SA-21 (P0) TOTP-nin sessiyadan qoşulması (✔2).**
- Təhdid: TOTP-siz hesabın (SSO ilə girən işçi; tələbə) oğurlanmış sessiyası öz TOTP-sini qoşur və `step_up_enroll` cavabını özü həll edir. Step-up belə hesab üçün heç nə qorumur.
- Nəzarət: tam sessiyada TOTP qoşmaq yenidən kimlik tələb edir: lokal parol, SSO hesabı üçün təzə OIDC girişi (`max_age=0`, `auth_time` yoxlanır). Qoşulanda sahibinə e-poçt. Qoşulmadan sonra 24 saat ərzində həmin hesabın step-up əməli `new_factor_action` xəbərdarlığı verir. Giriş axınındakı məcburi qoşma (`scope='enroll'`, parol indicə yoxlanıb) dəyişmir.
- Test: tam sessiyada parolsuz `mfa/enroll` 403; düzgün parolla 200 və outbox sətri; SSO hesabı köhnə `auth_time` ilə 403.
- Dəst: B1 (I-09).

**SA-22 (P0) Step-up kodunun sınanması.**
- Təhdid: oğurlanmış sessiya 6 rəqəmi sınayır; limit sessiya üzrədirsə yeni sessiya onu sıfırlayır.
- Nəzarət: 5 cəhd / 5 dəqiqə istifadəçi üzrə (`rate_hits`); 10 ardıcıl səhvdə sessiya bitir, sahibinə bildiriş, xəbərdarlıq. Bərpa kodu qəbul olunur və xərclənir. Kod bir dəfə keçir (`accept_step`). Səhv cavabı səbəbi ayırmır.
- Test: 6-cı cəhd 429; 10-cu səhvdən sonra sessiya yoxdur; iki sessiya eyni sayğacı bölüşür; eyni kod ikinci dəfə 401.
- Dəst: B1 (I-09), B3 (I-20).

**SA-23 (P0) Şərtli step-up.**
- Təhdid: dərc olunmuş balın dəyişməsi qaralama ilə eyni marşrutdur: `@R(stepup=True)` ya hər saxlamada kod istəyir, ya da heç vaxt. Yalnız `matrix.json` sütunu bunu sübut etmir.
- Nəzarət: marşrut bayrağı həmişə step-up istəyən marşrutlar üçündür; şərtli hallar (dərc olunmuş dəyərin dəyişməsi, işçi hədəfli əməl) `journal.service`-də `require_stepup(ctx)` ilə, hər yazıdan və limit sayğacından əvvəl. Hər şərtli hal üçün ayrıca test.
- Test: prod rejimində dərc olunmuş xananın dəyişməsi step-up-sız 403 və baza dəyişmir; eyni sorğuda qaralama xanası təkdirsə 200.
- Dəst: B3 (I-19).

**SA-24 (P0) 5 dəqiqəlik pəncərə, XSS və CSRF.**
- Təhdid: pəncərə sessiyaya aiddir: XSS və ya açıq qalmış brauzer pəncərə içində istənilən əməli edir. Yeni ekranlar istifadəçi mətni göstərir: səbəb, qaytarma qeydi, əmrin mövzusu, xəbərdarlıq mətni, admin sorğusunun səbəbi.
- Nəzarət: geri dönməyən dörd əməl pəncərəyə güvənmir, kodu gövdədə alır (`code`): düzəlişin tətbiqi (2-ci təsdiq), semestrin bağlanması, sxemin təsdiqi, admin sorğusunun təsdiqi. Bir neçə düzəliş üçün bir kodla toplu təsdiq marşrutu (TOTP 30 saniyədə bir dəfə keçir). Yeni JS-də bu sahələr yalnız `html` şablonu ilə; `raw()` qadağandır. Serverdə çap olunan sənəddə `html.escape`.
- Test: dörd əməl pəncərə açıq olsa da kodsuz 403; saxlanmış `<img src=x onerror=…>` yeni ekranların hər birində mətn kimi çıxır (e2e); yeni JS fayllarında bu sahələr üçün `raw(` yoxdur (statik test).
- Dəst: B2, B3 (I-19), B4.

**SA-25 (P0) Parolun bərpası.**
- Təhdid: token giriş jurnalına (`core/web.py:389-394` yolu yazır) və `Referer`-ə düşür; link `Host` başlığından qurulur; vaxt fərqi hesabın varlığını göstərir; e-poçt bombası; səhv TOTP tokeni yandırır (və ya sonsuz sınağa imkan verir).
- Nəzarət: link yalnız `--public-url`-dan qurulur; token URL fraqmentindədir (`/#/reset/…`), serverə yalnız POST gövdəsində gedir. Token 256 bit, hash, 30 dəqiqə, birdəfəlik; yenisi köhnəni ləğv edir. `forgot` sorğuda yalnız növbə sətri yazır, e-poçtu iş göndərir; mövcud olmayan hesab üçün eyni yazı həcmi (saxta sətir və ya sabit iş). Limit: IP üzrə 5/saat, hesab üzrə 3/saat (səssiz, cavab eynidir), ümumi hədd aşılsa xəbərdarlıq. İşçi: səhv TOTP tokeni yandırmır, 5 səhvdə yandırır. Uğurdan sonra avtomatik giriş yoxdur. Girişsiz POST mövcud origin yoxlamasından keçir.
- Test: outbox mətnində host `--public-url`-dur, sorğunun `Host`-u yox; giriş jurnalında token yoxdur; mövcud və olmayan hesab üçün cavab və yazılan sətir sayı eynidir; ikinci token birincini ləğv edir; başqa origin 403.
- Dəst: B3 (I-18).

**SA-26 (P0) Sorğu konteksti sızmır.**
- Təhdid: `contextvars` iş parçasında qalır (keep-alive, iş parçasının təkrar istifadəsi): növbəti sorğunun audit sətri əvvəlki istifadəçinin sessiyasını və IP-sini daşıyır. `X-Request-Id` müştəridən götürülsə jurnala mətn yeridilir.
- Nəzarət: kontekst `before()`-da qurulur, dispatcher-in `finally` blokunda sıfırlanır; sorğu ID-si yalnız serverdə yaranır (128 bit hex), müştərinin başlığı oxunmur. CLI və işlər `role='system'` və işin adını açıq qoyur.
- Test: eyni bağlantıda girişli sorğudan sonra girişsiz sorğunun audit sətrində sessiya izi yoxdur; müştərinin `X-Request-Id`-si cavabda və auditdə yoxdur.
- Dəst: B1 (I-08).

### E. Xəbərdarlıq və bildiriş

**SA-27 (P0) Xəbərdarlığın susdurulması.**
- Təhdid: tədris hissəsi öz əməlinin xəbərdarlığını qəbul edir. Admin xəbərdarlıq alıcısını deaktiv edir və ya e-poçtunu dəyişir (SA-01 bunu iki adminə bağlayır, amma iz də lazımdır). Universitet əhatəli aktiv tədris hissəsi qalmayıb: xəbərdarlıq heç kimə getmir.
- Nəzarət: xəbərdarlığı aktorun özü qəbul edə bilmir (403). Aktoru `academic_office` olan xəbərdarlıq leader-ə və `ZEKA_SECURITY_CONTACT`-a da gedir. `academic_office`, `leader`, `admin` hesabının statusu, e-poçtu, rolu dəyişəndə təhlükəsizlik əlaqəsinə xəbərdarlıq. Alıcı siyahısı boşdursa xəbərdarlıq leader və əlaqəyə gedir, `manage.py status` xəbərdar edir.
- Test: öz xəbərdarlığını qəbul 403; tədris hissəsinin əməli üçün leader-də bildiriş; alıcısız halda əlaqəyə outbox sətri.
- Dəst: B1 (I-10), B4 (I-23).

**SA-28 (P0) Bildirişin mətni.**
- Təhdid: e-poçt açıq gedir, push üçüncü tərəfin xidmətindən keçir (kanal classroom-undur): bal, tələbənin adı, səbəb, link tokeni mətnə düşərsə kənara çıxır.
- Nəzarət: tələbəyə bildirişin başlığı və mətni yalnız fənnin kodunu və «sistemə daxil olub baxın» deyir: bal, səbəb, aktor yoxdur. Tədris hissəsinə xəbərdarlıq e-poçtu: qayda, fənn kodu, say, keçid; tələbənin adı yoxdur. Başlıq tək sətirdir (`core/mail.py:71` bunu edir). `store.notify` ilə gedən mətn push-a da düşəcəyi üçün eyni qayda.
- Test: bal dəyişəndə `notifications` və outbox sətrində nə bal, nə səbəb, nə də ad var.
- Dəst: B2 (I-16), B4 (I-23); classroom ilə birləşmədə yoxlanır.

**SA-29 (P2) Xəbərdarlıq seli.**
- Təhdid: aktor çoxlu kiçik pozuntu ilə poçt qutusunu doldurur və əsl xəbərdarlığı gizlədir.
- Nəzarət: alıcıya saatda ən çox 10 xəbərdarlıq e-poçtu, artığı bir icmal; tətbiq içi siyahı tamdır və ciddiliyə görə sıralanır; kritik heç vaxt icmala düşmür.
- Test: 30 müxtəlif xəbərdarlıq → 10 e-poçt + 1 icmal; kritik ayrıca gedir.
- Dəst: B4 (I-23).

### F. Audit

**SA-30 (P1) İxrac və ekran.**
- Təhdid: CSV-də formula (`=`, `+`, `-`, `@`) səbəb və ad sahəsindən; syslog və JSONL-ə sətir yeridilməsi; simvolik keçidlə başqa fayla yazma; ölçüsüz səhifə; leader IP-ləri görür.
- Nəzarət: CSV-nin hər xanası `integration.domain.csv_cell`-dən keçir. JSONL və syslog mətni `json.dumps`-dur, syslog mesajı kəsilir. Kənar fayl `O_APPEND | O_NOFOLLOW`, 0600, `ZEKA_DATA`-dan kənarda. Səhifə ≤ 100 sətir; `request_id` və IP süzgəci formatla yoxlanır; süzgəclər bağlı parametrdir. `ip` və `session` sütunları yalnız `integrity.read`-ə (leader daxil) və adminə; `/api/admin/audit` rolları dəyişmir.
- Test: `=1+1` səbəbi CSV-də `'=1+1`; sətir sonu olan detal bir JSONL sətridir; kənar qovluq simvolik keçiddirsə iş yazmır və problem bildirir.
- Dəst: B4 (I-26).

### G. Şəxsi məlumat, saxlama, sorğu planları

**SA-31 (P0) INVENTORY və saxlama.**
- Təhdid: yeni cədvəllərdə şəxs sütunları siyahıdan kənar qalır; adminin `retention_days` ayarı (`legacy/r_admin.py:108`) sübutu silir; istifadə olunmuş bərpa tokenləri və IP-lər həmişə qalır.
- Nəzarət: hər yeni şəxs sütunu `INVENTORY`-də: `grade_events`, cədvəllər, sətirlər, düzəlişlər, əmrlər, sxem surətləri = saxla (akademik qeyd); `integrity_alerts`, `admin_requests` = audit müddəti qədər saxla, sonra anonimləşdir; `password_resets` = bitəndən 30 gün sonra sil; `audit.ip`, `password_resets.ip`, `sessions.anomaly_at` siyahıdadır. Tələbənin ixracı öz hadisələrini verir (IP-siz). Ümumi saxlama ayarı bu cədvəllərə toxunmur.
- Test: `test_privacy.py` yeni sütunlarla keçir; `retention_days=30` ilə təmizləmədən sonra `grade_events`, `integrity_alerts` sətir sayı dəyişmir; köhnə `password_resets` silinir.
- Dəst: B5 (I-29); sütunu əlavə edən hər dəst öz sətrini yazır.

**SA-32 (P0) İndekslər və trigger qiyməti.**
- Təhdid: dəftər, xəbərdarlıq, cədvəl siyahısı, audit süzgəci böyüyən cədvəlləri tam oxuyur; kilid triggeri hər davamiyyət sətrində bahalı alt sorğu işlədir və `ZEKA_TX_GUARD`-ı yıxır.
- Nəzarət: `grade_events(user_id, seq)`, `(course_id, seq)`, `(actor_id, seq)`, `(kind, seq)`, `(at)`; `integrity_alerts` təkrarsızlıq açarı `UNIQUE(rule, actor_id, course_id, hour)` və `(ack_at, severity, id)`; `grade_statements(term_id, status)`, `(group_id, status)`; `grade_corrections(status, expires_at)`, `(statement_id)`; `audit(ip, id)`, `(request_id)`; `password_resets(user_id, created_at)`. Kilid triggerləri yalnız ilkin açarla axtarır (davamiyyət: `lessons` PK → `grade_locks` PK).
- Test: `tests/load/test_query_plans.py` yeni oxu marşrutları ilə; universitet dəstində 30 xanalı saxlama və 30 qeydli davamiyyət triggerlərlə `ZEKA_TX_GUARD` altında keçir.
- Dəst: B1, B2, B4; yekun B5 (I-29).

**SA-33 (P1) Limitin açarı.**
- Təhdid: limit sessiya və ya IP üzrə sayılsa yeni girişlə sıfırlanır; sorğu sayılsa bir sorğuda 500 xana keçir.
- Nəzarət: yazma limitləri istifadəçi id-si üzrə və xana sayı ilə; girişsiz marşrutlar IP üzrə (`ZEKA_PROXY_HOPS` ilə). Limitə düşən cəhd hadisə yazmır, xəbərdarlıq verir.
- Test: eyni istifadəçinin iki sessiyası bir sayğacdır; 61 xanalı bir sorğu 429 və baza dəyişmir.
- Dəst: B3 (I-20).

### H. Prod rejimi və əməliyyat

**SA-34 (P0) Başlanğıc yoxlamaları.**
- Təhdid: açar baza qovluğunda və ya backup dəstindədir; kənar qovluq qurulmayıb: sistem «qorunur» görünür, sübut isə eyni diskdədir.
- Nəzarət: prod-da açar `ZEKA_DATA` içindədirsə server başlamır. `ZEKA_INTEGRITY_SINK`, `ZEKA_AUDIT_SINK` və ya SMTP yoxdursa server başlayır, amma `status`, `ops.check` və hər gün təhlükəsizlik əlaqəsinə gedən kök məktubu bunu yazır (kök məktubu SMTP-siz getmirsə `status` qırmızıdır). Step-up prod-da heç bir mühit dəyişəni ilə söndürülmür; demo marşrutları yoxdur.
- Test: alt proses: açar `ZEKA_DATA`-da → çıxış ≠ 0; kənar qovluqsuz prod → `status` çıxışında problem.
- Dəst: B1 (I-01), B4 (I-27).

**SA-35 (P1) Backup müqayisəsi.**
- Təhdid: yoxlama 7 şifrəsi açılmış tam bazanı diskdə qoyur; açılmış surət canlı bazaya qoşulub yazılır.
- Nəzarət: açılış 0700 müvəqqəti qovluğa (`ZEKA_DATA` və veb kökündən kənar), `finally`-də silinir; `mode=ro` + `PRAGMA query_only=1`; `ATTACH` yoxdur.
- Test: yoxlamadan sonra müvəqqəti qovluq yoxdur (xəta halında da); surətə yazı cəhdi xəta verir.
- Dəst: B4 (I-24).

**SA-36 (P0) Xarici LLM həqiqətən sönülüdür.**
- Təhdid: I-32 yalnız «konfiq yoxdursa `False`» deyir. `config.json` və ya `AZTU_LLM_*` serverdə qalsa və ya sonradan qoyulsa, razılıq verən tələbənin mətni kənara gedir: qərar «söndürülü»dür, «konfiqdən asılı» yox.
- Nəzarət: prod-da xarici çağırış yalnız `ZEKA_EXTERNAL_LLM=1` ilə mümkündür; onsuz `engine.llm_chat` şəbəkəyə çıxmır və `privacy.allowed(…, "external_ai")` `False`-dur. Bal, dəftər, xəbərdarlıq və səbəb mətnləri heç bir prompt-a daxil edilmir.
- Test: prod rejimi + provayder konfiqi + razılıq: çağırış oflayn mühərrikə düşür, `urlopen` çağırılmır (yamaqla sayılır).
- Dəst: B5 (I-32).

**SA-37 (P0) Başqa proqramlarla birləşmə.**
- Təhdid: classroom-un bal yazısı kilidi və əhatəni keçmir; onun push mətni balı daşıyır; sillabusun `rescheme` çağırışı köhnə `refresh_finals`-da qalır.
- Nəzarət: birləşmədə üç yoxlama: (1) `grades`, `final_grades`, `attendance`-a yazan SQL yalnız `journal/repo.py`-dədir (qat testi classroom faylları ilə keçir); (2) classroom-un siyahı və növbə sorğuları `journal.service.scope_students`-dən keçir (seminar müəllimi testi classroom marşrutları ilə); (3) SA-28 classroom bildirişlərinə tətbiq olunur.
- Test: `tests/unit/test_layers.py` və `tests/security/test_grade_integrity.py` birləşmiş budaqda.
- Dəst: B5, birləşmə.

## 3. Dəstlərə görə

| Dəst | Bəndlər |
|---|---|
| B1 | SA-02 (trigger), SA-04, SA-06, SA-08, SA-11, SA-20, SA-21, SA-22, SA-26, SA-27, SA-32, SA-34 |
| B2 | SA-05, SA-09 (cədvəllər), SA-10, SA-14, SA-15, SA-16, SA-17, SA-18, SA-19, SA-24, SA-28, SA-32 |
| B3 | SA-01, SA-02 (sorğu), SA-03, SA-22, SA-23, SA-24, SA-25, SA-33 |
| B4 | SA-07, SA-09 (yoxlama), SA-10 (yoxlama), SA-12, SA-13, SA-18, SA-27, SA-28, SA-29, SA-30, SA-34, SA-35 |
| B5 | SA-18 (yekun), SA-31, SA-32 (yekun), SA-36, SA-37 |

## 4. Qəbul olunan hədlər

- Açarı, bazanı və kənar qovluğu eyni şəxs tutursa sübut yalnız e-poçtla getmiş köklərdir. Kənar qovluğun başqa hostda olması runbook addımıdır, testlə sübut olunmur.
- İki admin, yaxud dekanlıq + tədris hissəsi + əmri daxil edən əlbir olarsa axın dayandırmır: iz, xəbərdarlıq və kənar kök qalır.
- Step-up pəncərəsi (5 dəqiqə) içində XSS adi yazan əməlləri edə bilər; dörd geri dönməyən əməl kodu ayrıca istəyir (SA-24).
- TOTP sirləri bazada açıqdır (R1): bazanı oxuyan şəxs step-up kodunu hesablayır. Bu proqram onu bağlamır; baza girişinin məhdudlaşdırılması (I-27) və kənar kök qalır.

## 5. Yoxlanmayanlar və risk

- Canlı sübut üç bənddir (✔1–✔3); qalanı kodun oxunması ilə çıxarılıb, hücum kimi icra olunmayıb.
- Plan hələ koda çevrilməyib: bəndlər gələcək koda aiddir, hər birinin testi yazılanda yoxlanacaq.
- SSO provayderinin `max_age` və `auth_time` dəstəyi (SA-21) yoxlanmayıb; dəstəkləmirsə SSO işçisi TOTP-ni yalnız iki adminli axınla qoşur.
- SA-15-in 14 günü və SA-16-nın «5 düzəliş» həddi real praktikaya görə seçilib; sahibin təsdiqi yoxdur.
- Giriş jurnalının yolla birgə sorğu sətrini yazıb-yazmadığı ayrıca yoxlanmayıb; SA-25 tokeni fraqmentə qoyduğu üçün nəticə dəyişmir.
