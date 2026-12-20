# Classroom (Task 50): qərarlar və axının strukturu

Mənbə: `docs/review/prod-readiness-2026-12-06.md` §3, push spike (`docs/plans/classroom-push-crypto-spike-2026-12-06.md`), kod (`modules/learning`, `legacy/periodic.py`, `modules/comms`, `legacy/store.py`). Brauzerdə axın bu addımda təkrar gəzilmədi: 2026-12-06 auditinin brauzer nəticəsi və kod oxunuşu əsas götürüldü (aşağıda qeyd var).

## 1. Qərarlar (hər biri bir cümlə səbəblə)

1. **Push**: tam Web Push, şifrələnmiş yük (RFC 8291 aes128gcm + RFC 8292 VAPID), təmiz Python, `backend/zeka/core/webpush.py` (I/O yoxdur). Səbəb: sıfır asılılıq qaydası, spike 4 ms/push və 6316 vektor göstərdi. `cryptography` istisnası yoxdur.
2. **Vektor testləri repoda**: RFC 6979, RFC 5869, FIPS 197, GCM test halları, RFC 8291 §5, RFC 8292 §2.4, NIST CAVP faylları. Wycheproof yalnız lisenziyası icazə verirsə (Apache-2.0: icazə verir, mənbə və hash README-də).
3. **Kanallar**: tətbiqdaxili (həmişə), push, e-poçt; hər istifadəçi hər bildiriş növü üçün push/e-poçt seçir (`users.prefs`, `comms/domain.wants_*`). Defolt: push açıq (brauzer icazəsi istifadəçi jesti ilə), e-poçt yalnız «24 saat qalıb», «qiymət», «yenidən işləməyə qaytarıldı». Səbəb: Classroom təcrübəsi, spam yoxdur.
4. **Xatırlatma**: son tarixə 48 s, 24 s, 2 s qalmış və son tarixdə («vaxt keçdi»), yalnız çatışmayan işə, yalnız aktiv qeydiyyatlı tələbəyə (`enrollments.begin_date <= gün < end_date`, `users.status='active'`, qrup/yarımqrup hədəfinə düşən). Hər biri bir dəfə: `reminders_sent(kind='classwork', threshold='48h:<due_at>')`; son tarix uzananda açar dəyişir və xatırlatma yenidən qurulur. Köhnə «24 s» bloku `periodic.reminders_sla`-dan çıxarılır (iki dəfə getməsin).
5. **Sakit saatlar**: defolt 22:00–08:00 (Asia/Baku), istifadəçi ayarı. Xatırlatma sakit saata düşərsə gecikdirilmir, **tez çəkilir** (sakit saatların başlanğıcına) və heç vaxt son tarixdən sonraya keçmir. Son tarixin özü sakit saata düşərsə «vaxt keçdi» yalnız tətbiqdaxili gedir, push/e-poçt getmir. Səbəb: tələbə gecə oyadılmır, amma xəbərdarlıq itmir.
6. **Gecikmiş job**: job dayanıbsa, yalnız ən yaxın keçməmiş pillə göndərilir, əvvəlkilər «göndərilib» yazılır (sel yoxdur). «Vaxt keçdi» son tarixdən 6 saat sonra qədər gedir.
7. **Abunə**: yalnız HTTPS və bilinən push xidməti hostları (`fcm.googleapis.com`, `*.push.services.mozilla.com`, `*.push.apple.com`, `*.notify.windows.com`); istifadəçiyə ən çox 5 abunə; 404/410 cavabında abunə silinir; yönləndirmə izlənmir, prod-da qeyri-ictimai ünvan send zamanı rədd edilir (`integration/webhooks.py` qaydası).
8. **VAPID açarı**: ilk startda `store.init()`-də yaranır, `data/vapid.json` (0600), `ZEKA_VAPID_PRIVATE` ilə əvəzlənə bilər. Verilənlər bazasında deyil (admin ayarları marşrutundan oxunmasın). Açar dəyişsə bütün abunələr etibarsızdır: runbook-da qeyd.
9. **Push yükü**: yalnız başlıq və qısa mətn və keçid; **bal heç vaxt yükdə olmur** («Yeni qiymət: Fənn X»). Səbəb: kilid ekranı görünür.
10. **Service worker**: `/sw.js` kökdən verilir (scope `/`), yalnız `push` və `notificationclick`; offline keş yoxdur (köhnə JS riski). `manifest.webmanifest` + ikonlar; iOS üçün «ana ekrana əlavə et» təlimatı profil ayarında.
11. **Tələbə yükləməsi**: yalnız öz göndərişi (10 fayla qədər, hər biri 25 MB, cəmi 50 MB, şəxsi şərh zənciri). Kurs materialı və elan faylı yalnız müəllim yükləyir (qalır 10 MB; ekrandakı «20 MB» yazısı düzəldilir). Moderasiyalı tələbə paylaşımı P3, bu proqramda yoxdur. Səbəb: Classroom modeli.
12. **Fayl təhlükəsizliyi (stdlib)**: uzantı ağ siyahısı (pdf, docx, pptx, xlsx, txt, md, csv, zip, py, c, cpp, h, java, m, ipynb, png, jpg; svg yox) + magic byte uyğunluğu; icra olunan növlər (exe, dll, bat, ps1, vbs, js, jar, msi, sh) rədd; OOXML-də `vbaProject.bin` və `.docm/.xlsm/.pptm` rədd; zip: ən çox 1000 üzv, açılmış ölçü ≤ 200 MB, sıxılma əmsalı ≤ 100, daxili zip dərinliyi ≤ 2, yol çıxışı (`..`) rədd. Hər fayl `Content-Disposition: attachment`, `nosniff`, `sandbox` CSP ilə verilir. Nəticə `files.scan` (`basic`) və etiket **«yoxlanılmayıb»** qalır («təmiz» deyilməz) — IT skaneri qoşulanda `scan='external'`. Səbəb: standart yoxlama virusu tapmır, ona görə yalan əminlik verilmir.
13. **Gecikmə**: mövcud `late_rule` (`mark`, `refuse`) saxlanılır; yeni cərimə növü yoxdur (istənməyib).
14. **Qaytarma modeli (Classroom kimi)**: qiymət müəllimdə qalır, tələbə **qaytarılana qədər** bal və rəyi görmür; «Qaytar» (tək və toplu) onu açır və bildirir. Jurnal qaralaması qiymətləndirmədə yazılır (indiki kimi, `journal.service` ilə) və dərc ayrıca addımdır, ona görə «qaytarma» jurnalı dəyişmir.
15. **Yenidən işləmə**: müəllim «yenidən işləməyə qaytar» deyir (qeyd məcburi, istəyə görə tələbəyə yeni son tarix); tələbə yeni versiya göndərir; köhnə versiyalar saxlanılır; qiymət son versiyaya aiddir. Dəfə limiti yoxdur, hər qaytarma auditdədir.
16. **Redaktə**: başlıq, mətn, fayl, son tarixi uzatmaq həmişə olar (qrup və tək tələbə üzrə uzatma da). Son tarixi qısaltmaq yalnız heç kim göndərməyibsə və ≥24 saat qalıbsa. Bal və komponent ilk qiymətdən sonra dəyişmir. Silmək yalnız göndərişsiz; göndərişli tapşırıq arxivlənir (`active=0`).
17. **Əhatə (S1)**: müəllim yalnız öz `teaching_units` qruplarını görür; tapşırıq `assignment_targets(group_id, subgroup)` ilə hədəflənir (boş = fənnin bütün qrupları, yalnız mühazirəçi/fənn rəhbəri üçün). Integrity proqramının S1 funksiyası gələndə o çağırılır; o vaxta qədər `classwork/service.scope_groups()` eyni mənanı `teaching_units`-dən oxuyur və tək əvəzlənmə nöqtəsidir. Admin tapşırıq və qiymət görmür/yazmır.
18. **Qiymət yazısı**: hər qiymət/bal yazısı yalnız `journal.service.write_cell` ilə (grade_events zənciri integrity-də). Sürətli və toplu qiymətləndirmə də hər tələbə üçün həmin yolla, birbaşa SQL yoxdur.
19. **Rubrika**: tapşırığa meyar × səviyyə cədvəli, bal cəmi = `max_score`; seçilmiş səviyyələrdən bal hesablanır, müəllim əl ilə əvəzləyə bilər (səbəblə). İlk qiymətdən sonra rubrika dəyişmir.
20. **Plagiat işarəsi**: yalnız müəllimə; eyni sha256 fayl və mətn oxşarlığı (`engine.similarity`, ≥0.85, mətn ≥200 simvol, tapşırıq mətni çıxarılır); eyni tapşırıq və eyni fənnin əvvəlki semestri. Job hesablayır (sorğuda yox). Etiket: «oxşarlıq işarəsi, qərar deyil»; avtomatik tədbir yoxdur, tələbə görmür.
21. **Elanlar**: sinif (fənn × qrup hədəfi) üzrə lent; mətn və müəllim faylları; tələbə yazmır (moderasiya yükü, qərar 11). Bildiriş: tətbiqdaxili + push, e-poçt defolt söndürülü.
22. **Sillabusa bağlama**: tapşırıqda `week` (1..N) və istəyə görə `topic_key`; yoxlama yalnız `syllabus.service` ilə (repo-ya yox). Sillabus proqramı sxemi dəyişirsə, bağlama yalnız həftə nömrəsində qalır. Bağlanmayan tapşırıq da olar.
23. **Təkrar istifadə**: müəllim öz əvvəlki semestr tapşırığını (eyni fənn kodu) köçürür: ad, mətn, fayllar, rubrika, həftə. Son tarix təklif edilir, təsdiq məcburi; göndəriş, bal və hədəf köçürülmür.
24. **Müəllimə bildiriş**: hər göndərişə push yoxdur (spam); yalnız Siniflərim sayğacları və gündəlik tətbiqdaxili xülasə. Tələbə şərhi müəllimə bildiriş verir.
25. **İşlərim**: testlər oxu-yalnız göstərilir; imtahanlar ayrıca sistemdir, yalnız tarix kimi çıxır.
26. **Saxlama və məxfilik**: `push_subscriptions`, göndəriş faylları və şərhləri `identity/repo.INVENTORY` və `data-inventory.md`-də (silmə: abunə silinir, göndəriş saxlanılır/anonimləşir).
27. **Açıq qalan sahibə aid**: yoxdur; skaner (qərar 12) IT-yə bağlıdır, etiketlə təhlükəsiz işləyir.

## 2. Aktorlar və əhatə

| Aktor | Nə edə bilər | Əhatə |
|---|---|---|
| Tələbə | işlərini görür, göndərir/yenidən göndərir, şərh yazır, bildiriş ayarı | yalnız aktiv qeydiyyatlı fənlər, hədəfə düşən qrup |
| Müəllim | tapşırıq/elan/rubrika yaradır, redaktə, uzadır, qiymətləndirir, qaytarır, xatırladır | yalnız öz `teaching_units` qrupları |
| Kafedra müdiri | oxuyur, qiymətləndirmir | kafedranın fənləri |
| Admin, ofis, rəhbər | tapşırıq/göndəriş görmür | — |

Hər yeni id-li handler üçün obyekt yoxlaması: `assignment_for`, `submission_for`, `announcement_for` (başqa əhatə = 404). Hər marşrut `tests/security/matrix.json`-da.

## 3. Göndərişin vəziyyətləri

`gözləyir` (sətir yoxdur, son tarix gəlməyib) → `çatışmır` (son tarix keçib, göndəriş yoxdur) → hər ikisindən `göndərilib` (`late` işarəsi ilə, `refuse` qaydasında son tarixdən sonra bloklanır) → `qiymətlənib` (müəllimdə, tələbəyə gizli) → `qaytarılıb` (bal və rəy açılır; son vəziyyət). `göndərilib`/`qiymətlənib` → `yenidən işləməyə qaytarılıb` → `göndərilib` (yeni versiya). Qaytarılmış (`qaytarılıb`) göndəriş dəyişmir; dəyişmək üçün müəllim əvvəlcə yenidən işləməyə qaytarır. Bloklar: qiymətlənmiş göndərişə tələbə yeni fayl əlavə edə bilməz; enrollment bitmiş tələbə göndərə bilməz (indiki `repo.enrolled` qaydası); icazəsiz fayl növü, zip-bomba, makro rədd edilir (400, tərcümə olunmuş mesaj).

## 4. Bildirişlər (kim, nə vaxt)

| Hadisə | Kimə | Kanal (defolt) |
|---|---|---|
| Yeni tapşırıq / elan | hədəf qrupun aktiv tələbələri | tətbiqdaxili + push |
| Son tarix dəyişdi, uzatma | təsirlənən tələbələr | tətbiqdaxili + push |
| 48 s / 2 s / son tarix | çatışmayan tələbə | tətbiqdaxili + push |
| 24 s | çatışmayan tələbə | tətbiqdaxili + push + e-poçt |
| Qiymət/rəy qaytarıldı, yenidən işləməyə qaytarıldı | tələbə | tətbiqdaxili + push + e-poçt |
| Tələbə şərhi / müəllim şərhi | qarşı tərəf | tətbiqdaxili + push |
| Müəllim «xatırlat» | seçilmiş çatışmayan tələbələr (eyni tələbəyə 12 saatda bir) | tətbiqdaxili + push |

Çatdırılma: `store.notify` eyni əməliyyatda `push_outbox` sətri yazır (`notify_email` kimi); `push.send` job-u (30 s) göndərir: partiya 200, TTL = min(son tarix, 24 s), uğursuzluqda 1,2,4… dəq. gözləmə, 410 → abunə silinir. Sorğu əməliyyatında şəbəkə yoxdur (`ZEKA_TX_GUARD`).

## 5. Kodla uyğunluq (qurula bilirmi)

- `assignments`/`submissions` var (0220), `submissions` üzərində `(assignment_id, student_id)` unikaldır: versiyalar ayrıca `submission_versions`/`submission_files` cədvəlində, əsas sətir cari vəziyyəti saxlayır.
- `learning/service.py` `submit/grade`-i `journal.write_cell` ilə çağırır: qalır, yalnız yeni `classwork` moduluna köçürülür (URL-lər dəyişmir); modullar bir-birinin `service.py`-ni çağırır.
- `store.MAX_FILE=10 MB` materiala qalır, göndəriş faylı üçün ayrıca hədd.
- Köhnə xatırlatma qeydiyyat tarixlərini yoxlamır (`enrollments` bütövlükdə): yeni job `repo.enrolled`-in tarix qaydasını toplu sorğu ilə təkrarlayır, indeks lazımdır (`tests/load/test_query_plans.py`).
- `/api/schedule` dərs cədvəlini qaytarır: son tarixlər ayrıca `deadlines` açarı kimi əlavə olunur, `timetable.week_of` toxunulmaz.
- Miqrasiyalar: 0500 göndəriş modeli, 0501 versiya/fayl/şərh, 0502 hədəf və uzatma, 0503 elan, 0504 push (abunə, outbox), 0505 rubrika, 0506 işarələr, 0507 sillabus bağı və köçürmə.
- Hər yenilik üçün: `matrix.json`, `INVENTORY`, `i18n/en|ru/classroom-*.json`, a11y `SCREENS`, `NAV` girişi (İşlərim, Siniflərim).

## 6. Yoxlanmadı və risk

- Brauzerdə cari axın bu addımda təkrar gəzilmədi, 2026-12-06 auditinə və koda əsaslandım.
- Integrity (S1, grade zənciri) və syllabus proqramlarının real interfeysləri hələ yoxdur: qərar 17, 18, 22 birləşmə zamanı uyğunlaşdırma tələb edə bilər.
- Təmiz Python P-256 sabit-vaxt deyil: yalnız efemer və VAPID açarı üçün qəbul edilib (spike qeydi). iOS-da push yalnız quraşdırılmış PWA-da işləyir, real cihazda yoxlanmayıb.
