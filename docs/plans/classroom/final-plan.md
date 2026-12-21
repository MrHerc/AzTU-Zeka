# Classroom (Task 50): yekun plan

Tarix: 2026-12-17. Mənbələr: `docs/review/prod-readiness-2026-12-06.md` §3, `docs/plans/classroom/decisions.md`,
`docs/plans/classroom-push-crypto-spike-2026-12-06.md`, kod (hər iddia aşağıda fayl:sətirlə) və brauzer gəzintisi
(2026-12-17, Chromium, müəllim 1440 px, tələbə 390 px, demo baza).

Bu sənəd `decisions.md`-ni əvəz etmir: orada yazılan qərarlar qüvvədədir. §1-dəki düzəlişlər istisnadır: ziddiyyətdə bu sənəd əsasdır.

## 0. Brauzer gəzintisinin nəticəsi (cari vəziyyət)

| Yoxlama | Nəticə |
|---|---|
| Müəllim fənn səhifəsi, «Tapşırıqlar» tabı, yeni tapşırıq (API 200) | işləyir |
| Tələbə fənn səhifəsində tapşırığı görür, mətn göndərir (200), 390 px-də üfüqi sürüşmə yoxdur | işləyir |
| Fayl sahəsi: `accept=".pdf,.docx,.jpg,.jpeg,.png"`, `multiple` yoxdur | boşluq 3 təsdiqləndi |
| `POST /api/files` ilə `.zip` və `.py` | 400 «Yalnız PDF, JPG, PNG və DOCX» |
| Qiymətdən sonra tələbə balı və rəyi dərhal görür; bildiriş siyahısında qiymət bildirişi yoxdur | boşluq 5, 6 təsdiqləndi |
| Qiymətdən sonra yenidən göndəriş | 400 «artıq qiymətləndirilib» |
| `PUT`/`DELETE /api/assignments/{id}` | 404 (boşluq 2) |
| `/sw.js`, `/manifest.webmanifest` | 404 (boşluq 14); brauzerdə `serviceWorker` və `PushManager` var |
| `/api/schedule` açarları | `days, events, now, week_start, week`: son tarix yoxdur (boşluq 1) |
| Tələbə və müəllim menyusu | «İşlərim», «Siniflərim» yoxdur |
| Demo bazada tapşırıq | yoxdur: `seed()` tapşırıq yaratmır |

## 1. Planın yoxlanması: düzəlişlər və tapılan çatışmazlıqlar

Hər sətir: nə yazılmışdı → kodda nə var → qərar.

1. **25 MB fayl mövcud yükləmə yolu ilə mümkün deyil.** `core/web.py:25` `MAX_BODY = 16 MB`, `/api/files` base64 JSON alır (`r_core.py:284`), gövdə yaddaşa oxunur (`web.py:354`). 16 MB JSON ≈ 12 MB fayl. Qərar: yeni xam yükləmə yolu (CW-10): `application/octet-stream`, gövdə handler yuvasından əvvəl diskə axıdılır, yaddaşda saxlanmır, eyni anda ən çox 4 yükləmə (artığı 503 + `Retry-After`).
2. **Xatırlatma açarı tələbə üzrə olmalıdır.** `reminders_sent`-in açarı `(kind, obj_id, threshold)`-dir (`0360_jobs.sql:8`), yəni tapşırıq üzrə. Sakit saat istifadəçinin ayarıdır, uzatma tək tələbəyə ola bilər, tələbə sonradan yazıla bilər. Qərar 4-ün açarı dəyişir: yeni cədvəl `classwork_reminders(assignment_id, student_id, tier, due_at, sent_at)`, açar `(assignment_id, student_id, tier)`; `due_at` dəyişəndə sətir yenilənir və pillə yenidən qurulur. Köhnə sətirlər son tarixdən 60 gün sonra silinir.
3. **Xatırlatmanın mətni pillənin adı deyil, real vaxtdır.** Sakit saata görə «2 saat» xatırlatması axşam 22:00-da gedə bilər. Mətn: «Son tarix sabah 09:00: {ad}». Test bunu yoxlayır.
4. **Mövcud qeydiyyat yoxlaması natamamdır.** `learning/repo.py:13` `begin_date`-i yoxlamır; köhnə xatırlatma (`periodic.py:101`) heç nəyi yoxlamır. Qrup: `enrollments.group_id` NULL olanda tələbənin öz qrupu sayılır (`0151:14`). Qərar: bir SQL köməkçisi `repo.audience(...)` (aktiv hesab, `begin_date <= gün < end_date`, effektiv qrup `COALESCE(e.group_id, u.group_id)`, yarımqrup, hədəf). Siyahı, göndəriş, sayğac, «kim göndərməyib» və xatırlatma yalnız onu işlədir; test beşinin eyni çoxluğu verdiyini yoxlayır.
5. **«Qaytarma» modeli köhnə məlumatı gizlətməməlidir.** İndi bal dərhal görünür. Miqrasiya 0500 qiymətlənmiş hər köhnə göndərişə `returned_at = graded_at` yazır.
6. **Jurnal və qaytarma iki ayrı şeydir.** Tələbə jurnalda yalnız dərc olunmuş balı görür (`journal/service.py:460`). Qaytarılmış bal tapşırığın balıdır; ekranda yazılır: «Rəsmi bal jurnalda dərc olunandan sonra sayılır». Müəllim kartında «N qiymət qaytarılmayıb» sayğacı var.
7. **Toplu bal bir jurnal çağırışı ilə yazılır.** `write_cell` hər çağırışda bütün cədvəli hesablayır (`journal/service.py:282`, `:528`). 120 tələbəyə ayrı-ayrı çağırış `ZEKA_TX_GUARD`-ı (200 ms) keçər. Qərar 18 dəqiqləşir: tək bal `write_cell`, toplu bal bir `journal.save_grades(cells=[...])` çağırışı. Hər ikisi `journal.service`-dir, birbaşa SQL yoxdur.
8. **Yenidən işləmə balı sıfırlayır və jurnala yazır.** Qiymətlənmiş iş yenidən işləməyə qaytarılanda cari bal versiya tarixçəsində qalır, cari `score` boşalır, komponentin cəmi `write_cell` ilə yenidən yazılır (səbəb: «Yenidən işləmə: {ad}»). Jurnal imtina etsə (dərc olunub və səbəb qısa, cədvəl bağlanıb), qaytarma da imtina edir və səbəbi göstərir.
9. **Göndərişsiz qiymət lazımdır.** Kağızda və ya şifahi müdafiə olunan iş, göndərməyənə 0. `submissions.submitted_at NOT NULL`-dur (`0220`); 0500 cədvəli yenidən qurur (`submitted_at` boş ola bilər).
10. **S1 üçün hazır funksiyalar var.** `journal._writable` (`service.py:226`) `timetable.service.audience` və `timetable.domain.attends` ilə işləyir. Qərar 17-dəki `scope_groups()` `teaching_units`-i özü oxumur, bu iki açıq funksiyanı çağırır (`classwork/service.scope`). Integrity S1-i gətirəndə yalnız bu funksiya dəyişir. Yazıda ikinci qoruma `write_cell`-in öz yoxlamasıdır (`:303`).
11. **Modul adı.** SPEC-in xəritəsində tapşırıq `learning`-dədir (SPEC.md:72). Integrity `learning`-də S1-i dəyişəcək; toqquşmamaq üçün `decisions.md` §5-dəki kimi yeni `modules/classwork/` qalır. SPEC-in xəritəsinə `classwork` sətri əlavə olunur (CW-52). `learning/service.may_teach` və `may_read_file`-a toxunulmur.
12. **Fayl üçün tək qapı.** `/api/files/{id}` susmaya görə `inline` verir (`r_core.py:333`), `sniff` hər ZIP-i `docx` sayır (`store.py:130`). Yeni fayllar `files.purpose` ilə işarələnir və yalnız `/api/classwork/files/{id}`-dən verilir (`attachment`, `sandbox`); köhnə marşrutlar `purpose`-lu fayla 404 verir (`r_core.py`-də bir sətir).
13. **`/sw.js` kökdən.** Statik fayllar yalnız `/static/`-dən verilir (`web.py:340`). `comms/routes.py`-də `@R("GET", "/sw.js", auth=False)` faylı kökdən verir; `web.py` dəyişmir. Manifest `/static/manifest.webmanifest`-dədir. CSP-də `worker-src` və `manifest-src` yoxdur, `script-src 'self'` və `default-src 'self'` yetir (`web.py:288`).
14. **VAPID açarının dəyişməsi.** Abunə `applicationServerKey`-ə bağlıdır. Açarın SHA-256 izi `settings`-də saxlanır; fərqlidirsə bütün abunələr silinir, klient növbəti açılışda açarı müqayisə edib yenidən abunə olur. `data/vapid.json` backup-a düşməlidir (CW-05-in meyarı).
15. **Ortaq cihaz.** Çıxışda klient abunəni ləğv edir və serverdən silir. Eyni `endpoint` başqa istifadəçi ilə gələrsə sətir ona keçir (`endpoint` unikal). Sessiya vaxtı bitib çıxış olmayıbsa push davam edir: yükdə bal yoxdur (qərar 9); risk §6-da.
16. **Açıq demo.** `ZEKA_ALLOW_OPEN_DEMO=1` olanda hamı eyni demo hesabıdır. Push abunəsi orada bağlıdır (ayar səhifəsi bunu yazır), yoxsa yad brauzerlərə bildiriş gedər.
17. **Push sürəti.** Ardıcıl göndərişdə bir push şəbəkə ilə 100–300 ms-dir; 300 tələbə × abunə = dəqiqələr, job runner tək axındır. Qərar: job-da 8 axınlı hovuz (stdlib), hər host üçün açıq saxlanan bağlantı, bir icra ən çox 20 saniyə (`comms/service.BUDGET_S` kimi). VAPID tokeni hər host üçün 12 saat yaddaşda saxlanır.
18. **Bildiriş növləri.** `comms/domain.KINDS`-də `assignment` var və e-poçtu susmaya görə açıqdır (`domain.py:19`). Qərar 3 üçün növlər ayrılır: `assignment` (yeni, dəyişdi; e-poçt sönülü olur), `deadline` (xatırlatma; e-poçt yalnız 24 saat pilləsi), `grade` (qaytarıldı, yenidən işləmə; e-poçt açıq), `announcement`, `comment` (e-poçt sönülü). Seçim etmiş istifadəçinin seçimi qalır. `store.notify`-a `email=True, push=True` arqumentləri əlavə olunur (mövcud çağırışlar dəyişmir).
19. **Push bütün bildiriş növlərinə aiddir.** Kanal `store.notify`-dadır, ona görə müraciət, imtahan, cədvəl bildirişləri də push ala bilir. Susmaya görə e-poçtda sönülü növlər push-da da sönülüdür.
20. **Ekrandakı «20 MB».** `frontend/js/teacher.js:15` `MAX_MB = 20`, server 10 MB (`store.py:120`). Düzəliş: 10 (CW-11).
21. **Demo məlumatı.** `seed()` tapşırıq yaratmır; «İşlərim» və «Siniflərim» demoda boş olardı. CW-53 demo tapşırıqlarını, göndərişləri və elanı səpir (`docs/DEMO.md`).
22. **Yük və sorğu planı.** `/api/me/work` və `/api/classes` oxu marşrutlarıdır: `tools/loadtest.py` oxu ssenarisinə, `tools/queryplan.py`-yə və dataset generatoruna (fakültə, universitet) tapşırıq və göndəriş əlavə olunur; `assignments(due_at)` indeksi lazımdır (mövcud indeks `(course_id, due_at)`-dır).
23. **Planlı dərc (qaralama).** Classroom-da tapşırıq qaralama və planlı ola bilər. `assignments.publish_at` modelə 0500-da daxil edilir, ekranı P2-dir (CW-44).
24. **Sillabus bağı yalnız oxuyur.** `syllabus.service.published_for` (`service.py:271`) versiyanın `data.plan[]`-ını verir. Tapşırıqda `week` və mövzunun mətn surəti saxlanır (sillabus dəyişəndə köhnə tapşırıq pozulmur). Sillabus moduluna toxunulmur.
25. **Plagiat: müqayisə dairəsi.** «Fənnin əvvəlki semestri» bütöv deyil: yalnız köçürülmüş tapşırığın mənbəyi (`copied_from` zənciri). Fayl mətni (pdf, docx, txt, kod) job-da çıxarılır, ilk 200 KB; ZIP açılmır.

Bu proqramda yoxdur (səbəblə): bütün göndərişlərin bir ZIP kimi endirilməsi (server cavabı yaddaşdan verir, axınlı cavab lazımdır); üzrlü sayılma («excused»), qrup işi, tələbə paylaşımı (qərar 11), Telegram və SMS, valideyn xülasəsi, sinif kodu.

## 2. Hədəf axın (ekran üzrə)

### Tələbə

- **«İşlərim»** (`#/student/work`, menyuda və alt paneldə). Tablar: «Görüləcək» (gözləyir, yenidən işləmə), «Çatışmır», «Göndərilib», «Qaytarılıb». Sətir: fənn, ad, son tarix (uzatma varsa öz tarixi), vəziyyət nişanı, «gecikib». Fənn filtri. Testlər oxu-yalnız, imtahan yalnız tarix kimi. Boş vəziyyətin mətni var.
- **Ana səhifə**: «Bu həftənin son tarixləri» kartı (ən çox 5, «hamısı» keçidi).
- **Dərs cədvəli**: hər günün altında həmin günün son tarixləri (saat, fənn, ad), keçidlə.
- **Tapşırıq səhifəsi** (`#/student/work/:id`): mətn, müəllimin faylları, həftə və mövzu, rubrika, son tarix. «İşim»: mətn, 10 fayla qədər (hər biri 25 MB, cəmi 50 MB), hər faylda yükləmə gedişi və «yoxlanılmayıb» etiketi, «Təhvil ver». Qiymətlənənədək yenidən təhvil yeni versiyadır; versiyalar görünür. Qaytarılandan sonra bal, rəy, rubrika səviyyələri. «Yenidən işləməyə qaytarılıb»: müəllimin qeydi və yeni son tarix. Şəxsi şərh zənciri.
- **Sinif lenti** (fənn səhifəsində): elanlar və faylları.
- **Profil → Bildirişlər**: hər növ üçün push və e-poçt açarı, sakit saatlar (susmaya görə 22:00–08:00), «Bu cihazda bildirişləri aç» (istifadəçi jesti), cihazların siyahısı və silmək, iOS üçün «Ana ekrana əlavə et» təlimatı.

### Müəllim

- **«Siniflərim»** (`#/teacher/classes`). Kart: fənn × qrup (yarımqrup), dərs növləri. Sayğaclar: yoxlanılmamış, çatışmayan, gecikmiş, qaytarılmamış; ən yaxın son tarix. Yuxarıda «Yoxlama növbəsi»: bütün siniflər üzrə yoxlanılmamış işlər, ən köhnəsi əvvəl.
- **Sinif səhifəsi** (`#/teacher/class/:course/:group`). Tablar: «Lent» (elanlar), «Tapşırıqlar» (həftə üzrə qruplaşmış), «Tələbələr» (hər tələbənin vəziyyət cədvəli).
- **Tapşırıq forması**: ad, mətn, fayllar, hədəf (öz qrupları), son tarix, bal, komponent, gecikmə qaydası, həftə və mövzu, rubrika, «indi dərc et / planla / qaralama», «əvvəlki tapşırıqdan köçür». Redaktə qaydaları: qərar 16.
- **Tapşırığın vəziyyət səhifəsi**: sütunlar göndərilib, çatışmır, qiymətlənib, qaytarılıb; «Kim göndərməyib» siyahısı, «Xatırlat» (seçilənlərə), «Uzat» (qrupa və ya tələbəyə), «Hamısını qaytar».
- **Sürətli qiymətləndirmə**: solda tələbə siyahısı, sağda iş (mətn, fayllar, versiyalar, oxşarlıq işarəsi), bal və ya rubrika, rəy, şəxsi şərh. Düymələr: «Saxla və növbəti», «Qaytar», «Yenidən işləməyə qaytar». Klaviatura: `J`/`K` növbəti/əvvəlki, `Ctrl+Enter` saxla və növbəti. Göndərişsiz tələbəyə də bal yazmaq olur.

### Kafedra müdiri (P2)

- Kafedranın fənləri üzrə sinif kartları və tapşırıq siyahısı, yalnız saylarla. Göndəriş məzmunu və oxşarlıq işarəsi görünmür.

### Vəziyyətlər (bir təmiz funksiya: `classwork/domain.state`)

`assigned` → `missing` (effektiv son tarix keçib, göndəriş yoxdur) → `submitted` (`late` işarəsi) → `graded` (yalnız müəllim görür; tələbəyə `submitted`) → `returned`. `submitted`/`graded`/`returned` → `revision` → `submitted`. Effektiv son tarix: tələbənin uzatması, yoxdursa qrupun uzatması, yoxdursa tapşırığın tarixi.

## 3. Sxem (miqrasiyalar 0500–0509)

| Fayl | Məzmun |
|---|---|
| `0500_classwork_model.sql` | `files.purpose`, `files.scan`; `assignments`: `week`, `topic`, `publish_at`, `published_at`, `copied_from`, `edited_at`; `submissions` yenidən qurulur: `submitted_at` boş ola bilər, `version_no`, `returned_at`, `returned_by`, `revision_at`, `revision_note`, `revision_due`; köhnə qiymətlilərə `returned_at = graded_at`; indeks `assignments(due_at)` |
| `0501_classwork_versions.sql` | `submission_versions`, `submission_files`, `assignment_files`, `work_comments(assignment_id, student_id, author_id, body, created_at)`; köhnə göndərişlər 1-ci versiya olur |
| `0502_classwork_targets.sql` | `assignment_targets(assignment_id, group_id, subgroup)`, `assignment_extensions`, `classwork_reminders` |
| `0503_class_posts.sql` | `class_posts`, `class_post_targets`, `class_post_files` |
| `0504_push.sql` | `push_subscriptions` (`endpoint` unikal), `push_outbox` (indeks `(status, next_at)`) |
| `0505_rubrics.sql` | `assignments.rubric` (JSON), `submissions.rubric_marks` (JSON), `submissions.score_reason` |
| `0506_similarity.sql` | `submission_texts` (çıxarılmış mətn, hash), `submission_flags` |
| `0507`–`0509` | ehtiyat: sorğu planı indeksləri, baxışın düzəlişləri |

Tətbiq olunmuş fayl heç vaxt dəyişmir. Şəxs saxlayan hər sütun `identity/repo.INVENTORY`-də və `docs/privacy/data-inventory.md`-dədir.

## 4. Qurma tapşırıqları

Hər tapşırıq üçün ümumi şərt (ayrıca yazılmır): yeni və dəyişən marşrut `tests/security/matrix.json`-da; id alan hər handler-də obyekt yoxlaması (`assignment_for`, `submission_for`, `post_for`, `file_for`; başqa əhatə 404); istifadəçiyə görünən mətn üç dildə (`i18n/en|ru/classroom-NN.json`, `tools/i18n.py stats` 100%); yanlış giriş tərcümə olunmuş 400; vaxt yalnız `store.now()`/`clock.now()`; SQL yalnız `repo.py`-də; `ruff`, `mypy`, `node --check` təmiz.

### Paket A: push kanalı (P1)

| Id | Tapşırıq | Fayllar | Qəbul meyarı (nə sübut edir) |
|---|---|---|---|
| CW-01 | Təmiz Python kripto: P-256 (ECDH, ECDSA RFC 6979), HKDF-SHA-256, AES-128-GCM, RFC 8291 `aes128gcm` şifrələmə və açma, RFC 8292 VAPID. I/O yoxdur, `legacy` idxal etmir | `backend/zeka/core/webpush.py`, `tests/unit/test_webpush.py`, `tests/vectors/webpush/` (+ README: mənbə, lisenziya, SHA-256) | Vektor qrupları keçir: RFC 6979 A.2.5, NIST CAVP SigVer və PKV, RFC 5869 A.1–A.3, FIPS 197, GCM TC 1–4, CAVP GCM 128 (şifrələmə və saxta teqli açma), RFC 8291 §5 və App. A (hər aralıq dəyər və mesaj baytbabayt), RFC 8292 §2.4, Wycheproof ecdsa/ecdh/hkdf/aes-gcm. Əyridən kənar `p256dh`, dəyişdirilmiş teq, 4096 baytdan böyük qeyd rədd olunur. Test: 1 KB şifrələmə medianı < 25 ms. `test_layers.py` keçir |
| CW-02 | Abunə modeli və marşrutlar: `GET /api/push/key`, `POST /api/push/subscribe`, `DELETE /api/push/subscriptions/{id}`, `GET /api/me/push`. HTTPS və bilinən hostlar (qərar 7), istifadəçiyə 5 abunə (ən köhnəsi silinir), eyni `endpoint` yeni sahibə keçir, açıq demoda 403 | `0504_push.sql`, `modules/comms/{domain,repo,service,routes}.py`, `tests/integration/test_push_api.py` | Testlər: `http://`, IP, `evil.example`, `fcm.googleapis.com.evil.tld` → 400; 6-cı abunə 1-cini silir; başqasının abunə id-si → 404; `ZEKA_ALLOW_OPEN_DEMO=1` → 403; imtahan sessiyası marşruta çatmır (`_exam_scope`) |
| CW-03 | `store.notify` push növbəsi: `push_outbox` sətri eyni əməliyyatda, yalnız abunəsi olan və növü açıq istifadəçiyə; `email=`, `push=` arqumentləri; yeni növlər və susmaya görə dəyərlər (§1.18); `prefs.push`, `prefs.quiet`; `PUT /api/me/notifications` push və sakit saatı qəbul edir | `legacy/store.py` (yalnız `notify`), `modules/comms/*`, `tests/unit/test_comms_domain.py`, `tests/integration/test_push_outbox.py` | Testlər: abunəsiz istifadəçiyə sətir yoxdur; növ söndürülübsə yoxdur; seçimsiz istifadəçidə `assignment` e-poçtu getmir, `grade` gedir; köhnə seçim (`email.assignment=true`) qalır; mövcud `test_email_outbox.py` keçir |
| CW-04 | Göndərmə job-u `push.send` (30 s): partiya 200, 8 axın, 20 s büdcə, `TTL`, `Urgency`, `Topic`; 201 → göndərildi; 404/410 → abunə silinir; 429/5xx → `Retry-After` və ya 1, 2, 4… dəq.; 400/401/403 → uğursuz və `ops` işarəsi; vaxtı keçmiş sətir atılır; yönləndirmə izlənmir; prod-da qeyri-ictimai ünvan rədd; əməliyyat açıq ikən şəbəkə yoxdur; mətn alıcının dilində | `modules/comms/service.py`, `legacy/periodic.py` (qeydiyyat), `tests/integration/test_push_send.py` | Yerli saxta push xidməti ilə test (göndərən funksiya əvəzlənir, ağ siyahı açılmır): gələn gövdə `webpush` açması ilə açılır və mətn alıcının dilindədir; VAPID başlığı CW-01 yoxlayıcısından keçir (`aud` = host, `exp` ≤ 24 s, `sub` var); 410 abunəni silir; 503 sətri gözlədir; yükdə bal yoxdur (bal olan bildirişdə belə); 600 sətir üç icrada bitir |
| CW-05 | VAPID açarı: ilk startda `data/vapid.json` (0600), `ZEKA_VAPID_PRIVATE` üstün; açar izi dəyişəndə abunələr silinir; `--workers`-də fork-dan əvvəl; `manage.py push-test --user U` | `legacy/store.py` (`init`) və ya `comms/service`, `backend/manage.py`, `docs/runbooks/push.md`, `infra/backup.sh` yoxlanır | Testlər: iki start eyni açarı verir; fayl icazəsi 0600 (POSIX); açar dəyişəndə `push_subscriptions` boşalır; backup arxivində `vapid.json` var; runbook: çıxış hostları, açar dəyişməsi, iOS şərti |
| CW-06 | PWA və klient: `/sw.js` (yalnız `push`, `notificationclick`, `pushsubscriptionchange`; keş yoxdur), `manifest.webmanifest`, ikonlar (192, 512, maskable), `frontend/js/push.js` (jestlə icazə, abunə, açar müqayisəsi, çıxışda ləğv), profil «Bildirişlər» bölməsi | `frontend/sw.js`, `frontend/manifest.webmanifest`, `frontend/img/`, `frontend/index.html`, `frontend/js/{push,main,shell}.js`, `frontend/css/m-push.css`, `comms/routes.py`, `tests/e2e/push.js`, `tests/integration/test_push_page.py` | Brauzer testi: `/sw.js` 200, `Content-Type` JS, `Cache-Control: no-cache`, scope `/`; `navigator.serviceWorker.ready` həll olunur; CDP `ServiceWorker.deliverPushMessage` ilə göndərilən yük bildiriş göstərir (başlıq və mətn) və klik `#link`-i açır; icazə yalnız düymə klikindən sonra soruşulur; SW `fetch` dinləmir (statik yoxlama); manifest Lighthouse-un «installable» şərtini keçir; a11y: `notification-settings` ekranı `SCREENS`-də |

### Paket B: model, fayllar, tələbə axını (P0–P1)

| Id | Tapşırıq | Fayllar | Qəbul meyarı |
|---|---|---|---|
| CW-07 | `modules/classwork/` yaradılır, tapşırıq axını `learning`-dən köçür (URL-lər qalır); `learning`-də `may_teach`, `may_read_file` yerində qalır; `scope()` (§1.10) və `repo.audience()` (§1.4) | `modules/classwork/{domain,repo,service,routes}.py`, `modules/learning/{routes,service,repo,domain}.py` (yalnız tapşırıq hissəsi çıxır), `legacy/routes.py`, `tests/unit/test_layers.py` | `test_assignments.py` (uyğunlaşdırılmış) keçir; `test_layers.py` keçir; **P0** test: seminar müəllimi başqa qrupun tələbəsini siyahıda görmür, göndərişini açanda 404, bal yazanda 403/404; fənn rəhbəri vahidsiz fənndə hamını görür; `audience` beş istifadə yerində eyni çoxluqdur; bitmiş və hələ başlamamış qeydiyyat, qeyri-aktiv hesab çoxluqda yoxdur |
| CW-08 | Sxem 0500–0502 və köçürmə | `backend/migrations/0500…0502`, `tests/migration/test_classwork_migration.py` | Test: köhnə bazada (mətnli, fayllı, qiymətli göndərişlər) miqrasiyadan sonra hər göndəriş 1-ci versiyadır, fayl `submission_files`-dədir, qiymətlinin `returned_at`-ı var, sətir sayı dəyişməyib; ikinci start heç nə dəyişmir |
| CW-09 | Fayl təhlükəsizliyi (təmiz funksiyalar): uzantı ağ siyahısı və magic byte, icra olunan növlər, OOXML makrosu, ZIP hədləri (qərar 12) | `modules/classwork/filecheck.py`, `tests/unit/test_filecheck.py`, `tests/fixtures/make_fixtures.py` | Hər qayda üçün qəbul və rədd nümunəsi: `.exe` adı `.pdf`; PDF başlıqlı `.docx`; `vbaProject.bin`-li docx; `.docm`; 1001 üzvlü zip; açılmış 201 MB; əmsal 101; 3 səviyyə iç-içə zip; `../` yolu; şifrəli zip (rədd); NUL baytlı `.py`; SVG. Zip-bomba yoxlaması faylı açmadan 1 s-dən tez bitir |
| CW-10 | Xam yükləmə: `@R(..., upload=N)` marşrutu üçün gövdə handler yuvasından əvvəl `data/uploads/tmp`-ə axıdılır (SHA-256 axında), eyni anda 4; `POST /api/classwork/files?name=`; `GET /api/classwork/files/{id}` (`attachment`, `nosniff`, `Content-Security-Policy: sandbox`); köhnə `/api/files/{id}` və `/preview` `purpose`-lu fayla 404; yetim və müvəqqəti fayl təmizliyi (24 s) | `core/web.py`, `legacy/common.py` (`R`), `legacy/r_core.py` (bir şərt), `modules/classwork/{service,routes,repo}.py`, `legacy/periodic.py` (təmizlik), `tests/integration/test_classwork_files.py` | Testlər: 25 MB fayl qəbul olunur və prosesin yaddaş zirvəsi < 10 MB artır (`tracemalloc`); 25 MB + 1 bayt → 413; `Content-Type: application/json` olmayan başqa marşrut əvvəlki kimi 415; 5-ci paralel yükləmə 503 + `Retry-After`; başqasının faylı 404; cavabda `attachment` və `sandbox`; yükləmə zamanı `GET /healthz` 1 s-dən tez cavab verir (handler yuvası tutulmur); `scan='basic'`, etiket «yoxlanılmayıb»; `LIMITS["upload"]` aşılanda 429; 24 saatdan köhnə yetim fayl silinir, bağlı fayl qalır |
| CW-11 | Təhvil və versiyalar: `POST /api/assignments/{id}/submit` `{text, file_ids}` (10 fayl, cəmi 50 MB, fayl özününkü və bu göndərişə aid), versiya tarixçəsi, `refuse` qaydası effektiv son tarixlə, `revision`-dan sonra yeni versiya; tələbə balı və rəyi yalnız `returned_at` varsa görür; `MAX_MB` düzəlişi | `modules/classwork/*`, `frontend/js/teacher.js:15`, `tests/integration/test_classwork_submit.py` | Testlər: 11 fayl → 400; cəmi 50 MB+ → 400; başqasının `file_id`-si → 400; qiymətlənmiş (qaytarılmamış) işə yeni versiya → 400 və cavabda bal yoxdur; qaytarılmamış işin `score`/`feedback`-i tələbə cavablarının heç birində yoxdur (siyahı, tək göndəriş, «İşlərim»); uzadılmış tələbə gecikmiş sayılmır; iki paralel təhvil bir versiya nömrəsi yaratmır |
| CW-12 | Şəxsi şərh zənciri: `GET/POST /api/assignments/{id}/comments?student=`; 2000 simvol, sürət həddi; qarşı tərəfə `comment` bildirişi | `modules/classwork/*`, `tests/integration/test_classwork_comments.py` | Testlər: tələbə yalnız öz zəncirini; əhatədən kənar müəllim 404; başqa tələbə 404; müəllimin şərhi tələbəyə, tələbəninki onu əhatə edən müəllimlərə bildiriş yazır; `audit_read` qeydi var |
| CW-13 | «İşlərim»: `GET /api/me/work?status=&course=&from=&to=` (tapşırıq, test, imtahan tarixi; sabit sayda sorğu), səhifə, ana səhifə kartı, cədvəldə son tarixlər, tapşırıq səhifəsi, çox fayllı yükləmə (gediş, ləğv, təkrar cəhd) | `modules/classwork/*`, `frontend/js/work.js`, `frontend/js/{main,shell,student,assignments}.js`, `frontend/css/m-work.css`, `frontend/index.html`, `tests/integration/test_my_work.py`, `tests/e2e/classwork.js` | Testlər: vəziyyətlər §2-dəki funksiya ilə üst-üstə düşür (hər vəziyyətdən bir nümunə); 6 fənn, 40 tapşırıqla sorğu sayı sabitdir (sayğacla); başqa qrupa hədəflənmiş tapşırıq siyahıda yoxdur; dərc vaxtı gəlməmiş tapşırıq yoxdur. Brauzer (1280 və 390 px, işıqlı və qaranlıq): menyuda «İşlərim», ana səhifədə həftənin kartı, cədvəldə son tarix, iki faylın yüklənib təhvil verilməsi, 390 px-də üfüqi sürüşmə yoxdur; `student-work`, `student-assignment` ekranları `SCREENS`-də, axe pozuntusu yoxdur |

### Paket C: müəllim axını (P1)

| Id | Tapşırıq | Fayllar | Qəbul meyarı |
|---|---|---|---|
| CW-20 | Hədəf, redaktə, uzatma, arxiv: `PUT /api/assignments/{id}`, `DELETE`, `POST …/extend` (qrup və ya tələbə), `POST/DELETE …/files`; qaydalar qərar 16; hədəf yalnız müəllimin əhatəsində; redaktəni müəllif və fənn rəhbəri edir | `modules/classwork/*`, `tests/integration/test_classwork_edit.py` | Testlər: göndəriş varkən qısaltma 409; 24 saatdan az qalanda qısaltma 409; ilk qiymətdən sonra bal və komponent 409; göndərişli tapşırıq silinmir, arxivlənir və tələbə siyahısından çıxır, göndərişlər oxunur; əhatədən kənar qrupa hədəf 400; uzatma təsirlənən tələbələrə bildiriş yazır və `classwork_reminders`-in `due_at`-ı ilə xatırlatma yenidən qurulur (CW-30 testi) |
| CW-21 | Qiymət, qaytarma, yenidən işləmə: `POST /api/submissions/{id}/grade` (bal jurnal qaralamasına), `POST /api/assignments/{id}/students/{uid}/grade` (göndərişsiz), `POST …/return` (tək və toplu), `POST /api/submissions/{id}/revision` (qeyd məcburi, yeni son tarix istəyə görə), toplu bal bir `save_grades` çağırışı | `modules/classwork/*`, `tests/integration/test_classwork_grade.py` | Testlər: hər bal yazısı `journal.service`-dən keçir (repo-da `grades` cədvəlinə SQL yoxdur: `test_layers` və grep testi); qaytarmadan əvvəl tələbə balı görmür, sonra görür və `grade` bildirişi alır (başlıqda bal yoxdur); toplu qaytarma 120 tələbədə bir sorğuda TX guard-dan keçir; yenidən işləmə balı sıfırlayır, komponent cəmi jurnalda azalır, köhnə bal versiyada qalır; jurnal imtina edəndə (dərc olunmuş xana, səbəbsiz) cavab həmin səbəbdir və heç nə dəyişmir; komponent sxemdən çıxıbsa 400 |
| CW-22 | «Siniflərim» API: `GET /api/classes` (kartlar və sayğaclar, sabit sayda sorğu), `GET /api/classes/{course}/{group}` (tapşırıqlar, tələbə cədvəli), `GET /api/assignments/{id}/status` (göndərilib, çatışmır, qiymətlənib, qaytarılıb; «kim göndərməyib»), `GET /api/classes/review` (növbə, səhifələnmiş) | `modules/classwork/*`, `tests/integration/test_classes.py`, `tests/load/test_query_plans.py` | Testlər: 12 kartda sorğu sayı 1 kartdakı ilə eynidir; sayğaclar əl ilə hesablanmış nümunə ilə üst-üstə düşür (çatışmayan, gecikmiş, yoxlanılmamış, qaytarılmamış); seminar müəllimi yalnız öz qruplarının kartını görür; 1 000 sətirdən böyük cədvəldə tam skan yoxdur |
| CW-23 | «Siniflərim» ekranları: kartlar, sinif səhifəsi, tapşırıq forması (fayl, hədəf, redaktə, uzatma), vəziyyət səhifəsi, sürətli qiymətləndirmə və qısayollar | `frontend/js/classes.js`, `frontend/js/{main,shell,teacher,assignments}.js`, `frontend/css/m-classes.css`, `frontend/index.html`, `tests/e2e/classwork.js` | Brauzer (1280 və 390 px, hər iki tema): müəllim tapşırıq yaradır (fayl və hədəflə), tələbə təhvil verir, müəllim `J`/`K` və `Ctrl+Enter` ilə iki işi qiymətləndirir, «Hamısını qaytar» edir, tələbə balı görür; 120 tələbəli siyahı 390 px-də üfüqi sürüşməsiz, sürüşən cədvəl `tabindex`, `role="region"` və adla; fokus bağlanan pəncərədən düyməyə qayıdır; `teacher-classes`, `teacher-class`, `teacher-grading`, `assignment-status` `SCREENS`-də |
| CW-24 | Sinif elanları: `GET/POST /api/courses/{id}/posts`, `PUT/DELETE /api/posts/{id}`, müəllim faylları, hədəf; tələbə yazmır; `announcement` bildirişi | `0503_class_posts.sql`, `modules/classwork/*`, `frontend/js/{classes,work}.js`, `tests/integration/test_class_posts.py` | Testlər: tələbə `POST` → 403; başqa qrupun tələbəsi elanı görmür; fayl yalnız hədəfdəki tələbəyə və əhatədəki müəllimə verilir; silinmiş elan lentdə yoxdur; yeni elan hədəfin aktiv tələbələrinə bir bildiriş yazır; `class-stream` ekranı `SCREENS`-də |

### Paket D: xatırlatmalar və bildiriş hadisələri (P0–P1)

| Id | Tapşırıq | Fayllar | Qəbul meyarı |
|---|---|---|---|
| CW-30 | Xatırlatma job-u `classwork.remind` (5 dəq.): pillələr 48 s, 24 s, 2 s, son tarix; təmiz funksiya `domain.fire_time(due, tier, quiet)` (sakit saata düşən vaxt sakit saatın başlanğıcına çəkilir); yalnız `audience`-dəki çatışmayan tələbə; `classwork_reminders` ilə bir dəfə; gecikmiş job yalnız ən yaxın keçməmiş pilləni göndərir, əvvəlkiləri yazır; tapşırığın yaradılmasından əvvələ düşən pillə göndərilmir; «vaxt keçdi» son tarixdən 6 saat sonraya qədər, sakit saatda yalnız tətbiqdaxili; e-poçt yalnız 24 s pilləsində; köhnə «24 saat» bloku `periodic.reminders_sla`-dan çıxır | `modules/classwork/{domain,service,repo}.py`, `legacy/periodic.py`, `tests/unit/test_reminder_times.py`, `tests/integration/test_classwork_reminders.py` | Vahid testləri (`clock.now` yamaqlanır): heç bir `fire_time` son tarixdən sonra deyil və sakit saatın içində deyil (xassə testi, 10 000 təsadüfi hal, sabit toxum); son tarix 09:00 → «2 s» pilləsi əvvəlki gün 22:00. İnteqrasiya: göndərmiş tələbə, bitmiş qeydiyyat, qeyri-aktiv hesab, başqa qrup heç nə almır; job iki dəfə işləyəndə ikinci dəfə 0 bildiriş; 30 saat dayanmış job bir bildiriş verir (sel yoxdur); uzatmadan sonra pillələr yeni tarixə görə bir də gedir; tək tələbənin uzatması yalnız ona təsir edir; mətn real son tarixi yazır; bir icra 300 tələbəli tapşırıqda TX guard-dan keçir; köhnə `test_periodic_jobs.py` uyğunlaşdırılıb və iki dəfə bildiriş yoxdur |
| CW-31 | Hadisə bildirişləri (§4 cədvəli, `decisions.md`): yeni tapşırıq (dərc anında), son tarix dəyişdi, uzatma, qaytarıldı, yenidən işləmə, şərh, elan; hər biri növü, kanalı və keçidi ilə | `modules/classwork/service.py`, `tests/integration/test_classwork_notify.py` | Cədvəlin hər sətri üçün test: kimə getdi (və kimə getmədi), növ, `email`/`push` bayraqları, keçid mövcud səhifəni açır; planlı tapşırıq dərc vaxtından əvvəl bildiriş vermir |
| CW-32 | «Xatırlat» düyməsi: `POST /api/assignments/{id}/remind` `{student_ids}`; yalnız çatışmayan və əhatədəki tələbə; eyni tələbəyə 12 saatda bir; müəllimin gündəlik xülasəsi (yoxlanılmamış işlərin sayı, yalnız tətbiqdaxili, sıfırdırsa getmir) | `modules/classwork/*`, `frontend/js/classes.js`, `legacy/periodic.py`, `tests/integration/test_classwork_remind.py` | Testlər: göndərmiş tələbə siyahıdadırsa atlanır və cavab neçəsinə getdiyini deyir; 12 saat içində ikinci cəhd o tələbəni atlayır; əhatədən kənar tələbə 404; xülasə gündə bir dəfədir və hər göndərişə ayrıca bildiriş yoxdur |

### Paket E: genişlənmələr və bağlanış (P2)

| Id | Tapşırıq | Fayllar | Qəbul meyarı |
|---|---|---|---|
| CW-40 | Rubrika: meyar × səviyyə, bal cəmi = `max_score`; seçimdən bal; əl ilə əvəzləmə səbəblə; ilk qiymətdən sonra dəyişmir | `0505_rubrics.sql`, `modules/classwork/*`, `frontend/js/{classes,work}.js`, `tests/unit/test_rubric.py`, `tests/integration/test_rubric.py` | Testlər: cəmi `max_score`-a bərabər olmayan rubrika 400; seçimlərin balı hesablanır; səbəbsiz əvəzləmə 400; qiymətdən sonra rubrika 409; tələbə səviyyələri yalnız qaytarılandan sonra görür |
| CW-41 | Sillabusa bağlama: `week`, mövzu surəti; `GET /api/courses/{id}/weeks` yalnız `syllabus.service` ilə; «Tapşırıqlar» həftə üzrə | `modules/classwork/*`, `frontend/js/{classes,work}.js`, `tests/integration/test_classwork_weeks.py` | Testlər: dərc olunmuş sillabusu olmayan fənndə bağlama boşdur və tapşırıq yaranır; plandan kənar həftə 400; sillabus dəyişəndə köhnə tapşırığın mövzu mətni qalır; `classwork` `syllabus/repo` idxal etmir (`test_layers`) |
| CW-42 | Təkrar istifadə: `GET /api/courses/{id}/assignments/sources`, `POST …/copy` (ad, mətn, fayllar, rubrika, həftə; son tarix təsdiqlə; göndəriş, bal, hədəf köçmür; `copied_from`) | `modules/classwork/*`, `frontend/js/classes.js`, `tests/integration/test_classwork_copy.py` | Testlər: mənbə yalnız müəllimin öz əvvəlki tapşırığı, eyni fənn kodu; başqasınınkı 404; son tarixsiz köçürmə 400; köçürülmüş tapşırıqda göndəriş və hədəf yoxdur, fayl və rubrika var |
| CW-43 | Oxşarlıq işarəsi: job `classwork.similarity` (təhvildən sonra, büdcəli): eyni SHA-256, mətn oxşarlığı ≥ 0,85 (mətn ≥ 200 simvol, tapşırığın mətni çıxılır), eyni tapşırıq və `copied_from` mənbəyi; yalnız müəllimə, «oxşarlıq işarəsi, qərar deyil» | `0506_similarity.sql`, `modules/classwork/*`, `legacy/periodic.py`, `frontend/js/classes.js`, `tests/integration/test_similarity.py` | Testlər: iki eyni fayl işarələnir; tapşırıq mətnini köçürən iki qısa cavab işarələnmir; tələbənin heç bir cavabında işarə yoxdur (bütün tələbə marşrutları üzrə açar yoxlaması); kafedra müdiri görmür; sorğuda hesablama yoxdur (job işləməyibsə işarə boşdur); 300 göndərişli tapşırıq büdcə ilə hissə-hissə bitir |
| CW-44 | Planlı dərc və qaralama: `publish_at`; job vaxtında dərc edir və bildirir | `modules/classwork/*`, `frontend/js/classes.js`, `tests/integration/test_classwork_publish.py` | Testlər: qaralama tələbədə heç yerdə görünmür (siyahı, «İşlərim», cədvəl, birbaşa id → 404); vaxt gələndə bir dəfə dərc və bir bildiriş; xatırlatma dərc olunmamış tapşırığa getmir |
| CW-45 | Kafedra müdirinin oxu görünüşü: kafedranın fənlərinin kartları və tapşırıq siyahısı, yalnız saylar | `modules/classwork/*`, `frontend/js/classes.js`, `tests/integration/test_classes_head.py` | Testlər: başqa kafedranın fənni 404; göndəriş mətni, fayl və işarə açarları cavabda yoxdur; yazı marşrutları 403/404 |
| CW-50 | Məxfilik: yeni cədvəllər `INVENTORY` və `data-inventory.md`-də; ixrac və silmə (abunə silinir, göndəriş saxlanılır və anonimləşir, şərh müəllifi anonimləşir); saxlama: `push_outbox` 30 gün, `classwork_reminders` 60 gün | `modules/identity/repo.py`, `docs/privacy/data-inventory.md`, `legacy/periodic.py`, `tests/integration/test_privacy.py` | `test_privacy.py` keçir; ixracda tələbənin göndərişləri, versiyaları, şərhləri var, başqasının yoxdur; silmədən sonra abunə yoxdur |
| CW-51 | Miqyas: dataset generatoru (fakültə, universitet) tapşırıq, göndəriş, elan səpir; `loadtest` oxu ssenarisinə `/api/me/work`, `/api/classes`; `queryplan` | `tools/loadtest.py`, `tools/queryplan.py`, `tests/load/test_query_plans.py`, `docs/perf/baseline.md` | `tools/queryplan.py --dataset university` tam skan tapmır; oxu ssenarisi 300 klientdə 0 xəta və baza göstəricisindən ən çox 10% aşağı; nəticə `baseline.md`-də |
| CW-52 | Sənədlər: `SPEC.md` xəritəsində `classwork` və `comms`-da push; `docs/CODEMAP.md`; `CLAUDE.md` «Things that will bite you» (yükləmə yolu, qaytarma modeli, xatırlatma açarı, VAPID); `docs/runbooks/push.md` | sənədlər | Baxış: hər yeni qayda bir cümlə ilə və fayl adı ilə var |
| CW-53 | Demo: `seed()` cari semestrə tapşırıqlar (gözləyən, çatışmayan, göndərilmiş, qiymətlənmiş, qaytarılmış, yenidən işləmə), hədəflər, rubrikalı biri, elan; `docs/DEMO.md` bölməsi | `legacy/store.py` (`seed`), `content/`, `docs/DEMO.md`, `tests/integration/test_demo_classwork.py` | Test: təzə demo bazada tələbənin «İşlərim»-ində hər vəziyyətdən ən azı biri, müəllimin «Siniflərim»-ində sıfırdan fərqli sayğaclar var; toxum deterministikdir (`random.Random(42)`); mövcud toxum testləri keçir |

## 5. Yoxlama (paketin sonunda və yekunda)

```bash
python -m pytest tests/unit/test_webpush.py tests/unit/test_filecheck.py tests/unit/test_reminder_times.py -q
python -m pytest tests/integration -k "push or classwork or classes or my_work or assignments or similarity or rubric" -q
python tests/security/test_authz_matrix.py && python -m pytest tests/security -q     # fərqə baxılır
python -m pytest tests/integration/test_privacy.py tests/unit/test_layers.py tests/load -q
python -m pytest tests/integration/test_a11y.py tests/integration/test_e2e_smoke.py -q   # npm ci --prefix tests/e2e lazımdır
ruff check . && mypy && for f in frontend/js/*.js frontend/sw.js; do node --check "$f"; done
python tools/i18n.py lint && python tools/i18n.py extract && python tools/i18n.py stats   # 100%
python tools/queryplan.py --dataset university
python -m pytest -q                                   # tam dəst, yekunda
```

Əl ilə yoxlama (CI sübut edə bilmir, sahibin cihazları ilə): Android Chrome, masaüstü Firefox və Edge, iOS 16.4+ (ana ekrana quraşdırılmış) üzərində real push: abunə, 2 saat pilləsi, bildirişə klik. `manage.py push-test --user U` ilə. Prod serverdən push hostlarına çıxış (`docs/runbooks/push.md`).

Baxış: hər paketdən sonra kod baxışı, hər tapıntı ayrı agentlə təkzib olunmağa çalışılır, yalnız təsdiqlənən düzəldilir (sahibin qaydası).

## 6. Paketlərin sırası və asılılıq

| Paket | Tapşırıqlar | Asılıdır | Əsas fayllar |
|---|---|---|---|
| A. Push kanalı | CW-01…06 | — | `core/webpush.py`, `modules/comms/`, `frontend/sw.js`, `push.js`, 0504 |
| B. Model, fayllar, tələbə | CW-07…13 | — (A ilə paralel ola bilər) | `modules/classwork/`, `core/web.py`, `work.js`, 0500–0502 |
| C. Müəllim | CW-20…24 | B | `modules/classwork/`, `classes.js`, 0503 |
| D. Xatırlatma və bildirişlər | CW-30…32 | A (kanallar), B, C (uzatma) | `classwork/domain.py`, `legacy/periodic.py` |
| E. Genişlənmə və bağlanış | CW-40…45, CW-50…53 | A–D | 0505–0506, `tools/`, sənədlər, `seed()` |

Ortaq fayllar (birləşmədə diqqət): `tests/security/matrix.json`, `identity/repo.INVENTORY`, `legacy/periodic.py`, `legacy/store.py` (`notify`, `seed`), `frontend/js/shell.js` (`NAV`), `frontend/index.html`, `core/web.py`. Integrity ilə toxunma nöqtələri: `classwork/service.scope` (S1) və `journal.service.write_cell`/`save_grades` (zəncir); syllabus ilə: yalnız `syllabus.service.published_for` oxunur.

## 7. Yoxlanmayanlar və qalan risk

- Brauzerdə yalnız cari axın gəzildi (§0); hədəf ekranlar hələ yoxdur. Qaranlıq rejim, axe və 120 tələbəli siyahı bu addımda sınanmadı (CW-13, CW-23 meyarlarıdır).
- Real push xidmətləri (FCM, Mozilla, Apple, WNS) bu mühitdən əlçatan deyil: CI yalnız şifrələməni, VAPID-i və service worker-in davranışını sübut edir. Real cihaz yoxlaması əl ilədir.
- Təmiz Python P-256 sabit-vaxtlı deyil (spike qeydi): efemer açar və VAPID üçün qəbul edilib. Spike-ın kodu itib, CW-01 onu yenidən qurur; 4 ms rəqəmi yenidən ölçülməlidir.
- Integrity və syllabus proqramlarının son interfeysləri hələ yoxdur: `scope()`, `write_cell` və `published_for` birləşmədə uyğunlaşdırıla bilər. Integrity bağlanmış cədvəldən sonra yazını qadağan etsə, qiymət və yenidən işləmə həmin səbəbi qaytarmalıdır (CW-21 bunu ötürür).
- `core/web.py`-dəki yükləmə dəyişikliyi sorğu yolunun mərkəzindədir: `tests/integration/test_security_review.py` və yük testi dəyişiklikdən sonra tam keçməlidir.
- Sessiyası bitmiş, amma çıxış edilməmiş ortaq cihaza push gedə bilər; yükdə bal yoxdur, başlıqda fənn və tapşırıq adı var.
- Disk: 10 000 tələbə × semestrdə 30 iş × orta 3 MB ≈ 900 GB yuxarı hədd (eyni fayl bir dəfə saxlanır). Disk həddi və xəbərdarlığı runbook-da yazılmalıdır; ölçülməyib.
- «Yoxlanılmayıb» etiketi qalır: stdlib yoxlaması virusu tapmır. Kənar skaner IT-dən asılıdır.
- İmtahan zamanı gələn push ayrıca saxlanmır (imtahan səhifəsi SEB-dədirsə sistem bildirişi görünmür; adi brauzerdə görünə bilər).
