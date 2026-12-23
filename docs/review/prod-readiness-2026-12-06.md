# Zəka: real prod, qiymət təhlükəsizliyi və dərs prosesi

Bu cavab üç auditə əsaslanır (commit `dc8ec9f`). Təhlükəsizlik və dərs prosesi auditləri demo nüsxədə sınaqla aparılıb. Prod siyahısı isə yalnız kod və sənədlərin oxunmasından çıxıb. Əsas repo-ya toxunulmayıb.

**Qısa nəticə**
- Buraxılış qapısı keçilməyib. Checkpoint F-in 4 bəndindən 3-ü açıqdır. Task 44-ün 6 bəndinin hamısı açıqdır.
- Sizdən altı məlumat gözlənilir: hədəf server, Windows SEB testi, istinad .seb faylı, insident əlaqələri, təhlükəsizlik əlaqəsi və T0.
- Qiymətin dəyişdirilməsinə qarşı müdafiə kifayət deyil. Altı yüksək ciddilikli zəiflik sınaqla təkrarlanıb təsdiqlənib.
- Tələbə üçün «İşlərim», müəllim üçün «Siniflərim» görünüşü yoxdur. Push bildirişi də yoxdur.

Səy şkalası: S bir neçə gün, M 1–3 həftə, L bir aydan çox və ya üçüncü tərəfdən asılı.

---

## 1. Real prod üçün lazım olanlar

### Kritik (buraxılışdan əvvəl)

| Nə | Niyə | Kim | Status |
|---|---|---|---|
| Hədəf server: host, OS, disk, ikinci backup hostu | Deploy, yük testi, bərpa məşqi və xəbərdarlıqlar ondan asılıdır | siz + AzTU İT | yoxdur |
| Altı boş məlumat (`docs/runbooks/release-v1.md:12-19`) | Buraxılış qapısının şərtidir | siz | yoxdur |
| Qiymət bütövlüyü düzəlişləri (bölmə 2, P0) | Müəllim, dekanlıq və admin qiyməti tək başına dəyişə bilir. Bəzi hallarda bunu heç nə tutmur | mən | yoxdur |
| Seminar müəlliminin əhatəsini düzəltmək | Bir qrupun müəllimi başqa qrupların işlərini oxuyur və qiymətləndirir | mən | yoxdur |
| Hədəf serverdə yük testi: 1000 istifadəçi qarışıq və 500 imtahan, hər biri 300 s, p95 < 500 ms. Nəticə `docs/perf/target.md`-yə yazılsın | Ölçmə yalnız dev maşında aparılıb. Bu fayl hələ yoxdur | mən + AzTU İT | yoxdur |
| İkinci maşında bərpa məşqi. Açarın serverdən kənarda nüsxələri | Backup kodu hazırdır. Bərpa yalnız dev maşında sınanıb | siz + AzTU İT | qismən |
| Köhnə sistemlər üçün mapping: AMAS, DrSys, KOICA Academic | Yalnız `sample-sis.json` nümunəsi var. İxrac formatı bəlli deyil | siz + AzTU İT + operatorlar | yoxdur |
| T0 ixracı, wave 0 importu və uzlaşma. Fərq ya 0 olmalı, ya da hər biri izah edilməlidir | Köhnə sistemi əvəz etməyin şərtidir | siz + köhnə sistemin operatoru | yoxdur |
| Domen, DNS, 80/443 portları, TLS | Caddy sertifikatı ala bilməlidir | AzTU İT | qismən |
| SMTP relay | Host verilməsə heç nə e-poçtla getmir | AzTU İT | qismən (kod hazırdır) |
| Kənar `/healthz` monitoru və adı bəlli alıcı. Hər xəbərdarlıq bir dəfə sınansın | Tətbiqin öz yoxlamaları var, kənar monitor yoxdur | siz + AzTU İT | qismən |
| Prod ayarları: `ZEKA_MODE=prod`, `infra/compose.yml`, `create-admin`. Render, `compose.demo.yml`, `ZEKA_ACCESS_CODE`, `ZEKA_ALLOW_OPEN_DEMO` və növbəti semestrin demo datası prod-a keçməsin | Render-in pulsuz planında baza hər başlanğıcda yenidən qurulur, yükləmələr itir | mən + AzTU İT | kodda var, tətbiq edilməyib |
| Hüquqşünasın razılıq formasını yazılı təsdiqi (Maddə 8) | Qanun yazılı razılıq və ya gücləndirilmiş e-imza tələb edə bilər. Rədd olunsa, iki AI köməkçisi bağlanır | siz + hüquqşünas | qismən |
| İnformasiya sisteminin dövlət qeydiyyatı (998-IIIQ, Maddə 15) | Qanun tələbidir. Xülasə bölməsi qaralama halındadır | siz + hüquqşünas | yoxdur |
| Kənar penetrasiya testi (ASVS Level 2, hər il təkrar) | Heç vaxt aparılmayıb. ROADMAP-ın meyarıdır | siz (pullu) | yoxdur |
| Yazılı buraxılış qərarınız, sonra `v1.0.0` teqi | Qapının son bəndidir | siz | yoxdur |

### Vacib (pilotla paralel)

| Nə | Niyə | Kim | Status |
|---|---|---|---|
| SSO: `sso.aztu.edu.az` OIDC dəstəkləyirmi? | OIDC klienti var. SAML və CAS əhatədən kənardır | AzTU İT | qismən |
| Parolun özünə xidmətlə bərpası | Hazırda parolu dekanlıq və ya İT verir. 10 000 istifadəçidə bu ağır yükdür və hesabı ələ keçirməyin əsas yoludur | mən | yoxdur |
| TOTP sirlərini şifrələmək (R1) | Bazadan kənar açarla şifrələnir (AES-128-GCM, `0550`); paket lazım olmadı | mən | var (2026-12-23) |
| Sənədləri bazadan kənar açarla imzalamaq (R2) | Sənədlər və dərc olunmuş sillabuslar həmin açarla imzalanır (`0550`) | mən | var (2026-12-23) |
| İnsident runbook-una adlar və telefonlar. Tabletop məşqi | Runbook hazırdır, adlar boşdur | siz | qismən |
| `security.txt`: `ZEKA_SECURITY_CONTACT` və `ZEKA_SECURITY_EXPIRES` | İkisi də verilməsə səhifə açılmır | siz | qismən |
| Növbətçilik, eskalasiya, platformanın SLA-sı | Cavab müddətləri yazılıb, adlar yoxdur | siz + AzTU İT | yoxdur |
| Yamaq müddətləri və asılılıq siyasəti | Yazılı formada yoxdur | siz | yoxdur |
| Mərkəzi log anbarı və logların saxlanma siyasəti | Docker logları 50 MB × 5 ilə məhduddur | AzTU İT | qismən |
| Bir node-da SQLite: HA və failover yoxdur | Bir server sıradan çıxsa, bütün sistem dayanır | siz | yoxdur (ya yazılı qəbul, ya ehtiyat server) |
| Real data ilə cutover məşqi. Qeyd sahibi üçün A variantının təsdiqi | Yoxlama siyahısı var, heç vaxt məşq edilməyib | siz | qismən |
| Akademik qaydalar: 25% qayıb, rəsmi təqvim, təkrar imtahan, status əmrlərini kim daxil edir | SPEC-in açıq sualları 15, 16, 17, 22 | siz | yoxdur |
| DPIA | Layihə hazırdır: `docs/privacy/dpia.md` (2026-12-23). Hüquqşünasın rəyi, universitetin boş yerləri və imza qalır | siz | qismən |
| Kafedralardan Forma №3 faylları | Kod hazırdır | siz | kodda var, fayllar gözlənilir |
| Təlim: müəllim, dekanlıq, tədris hissəsi | Material portaldadır: «Bələdçi mərkəzi», 8 rol, üç dil (2026-12-23). Təlim cədvəli yoxdur | siz | qismən |
| Pilot fakültə, başlama və keçid tarixləri | SPEC-in açıq sualı 9 | siz | yoxdur |
| 10 000 istifadəçi üçün kommunikasiya planı və aktivləşdirmə kodlarının paylanması | Kodları dekanlıqlar paylamalıdır | siz | yoxdur |
| Windows CI və GitHub Actions-da real işə salma. Təşkilat reposu üçün gitleaks lisenziyası | Son tam qaçış lokal olub: 2175 test keçib, 2 test buraxılıb | mən + siz | qismən |
| Push bildirişləri, «İşlərim», «Siniflərim» | Bölmə 3-ə baxın | mən | yoxdur |

### Sonra

| Nə | Niyə | Kim | Status |
|---|---|---|---|
| ASAN İmza / SİMA | Sənədlər "pilot, hüquqi qüvvəsi yoxdur" kimi qalır. Sənədi nəyin etibarlı etdiyini nazirlik və ya universitet deməlidir | siz + hüquqşünas | yoxdur (layihədə təxirə salınıb) |
| mygov ID, TMİS, "Tələbə-məzun" (indi yalnız fayl ixracı), LTI, SAML, mobil tətbiq, təhsil haqqı, yataqxana, kitabxana | SPEC-də təxirə salınıb | siz (əhatə qərarı) | yoxdur |
| Postgres-ə keçid | Yalnız hədəf serverdə p95 hədəfi keçilməsə | mən | planda |
| Backup açarının illik məşqi | Açarın işlədiyini il ərzində sübut etmək üçün | siz + AzTU İT | yoxdur |

---

## 2. Təhlükəsizlik: qiymətin dəyişdirilməsinə qarşı

Rol yoxlamaları güclüdür. Tələbə heç nə yaza bilmir. Təhlükə içəridən gəlir: müəllim, dekanlıq, admin və bazaya çıxışı olan şəxs. Bunu tutan iş hazırda yoxdur.

Diqqət: prod auditi qiymət müdafiəsini "var" saymışdı. Checkpoint F də "açıq yüksək tapıntı yoxdur" demişdi. Sınaqlı audit bu iki nəticəni təkzib edir.

### 2.1 Təsdiqlənmiş zəifliklər

| # | Nə baş verir | Ciddilik | Necə təsdiqlənib |
|---|---|---|---|
| V1 | Müəllim açıqlanmış onlayn imtahan balını jurnalda dəyişdi, səbəb kimi "yox" yazdı. Cədvəldə ziddiyyətli sətir çıxdı: points 16.7, total 52.0. `exam-verify` isə "OK" dedi | yüksək | sınaq |
| V2 | Cədvəl bağlandıqdan sonra Kollokvium və Laboratoriya balları açıq qalır. Cəm 18.7-dən 46.7-yə qalxdı. Bağlanmış cədvəl hələ də 18.7/F göstərir. 3 simvolluq səbəb kifayət edir | yüksək | sınaq |
| V3 | Kağız imtahan heç vaxt bağlanmır. Yekun 35.2 F-dən 82.2 B-yə qalxdı, səbəb "xxx" idi. Təsdiq tələb olunmur, tələbəyə bildiriş getmir. Keçmiş semestrlər də açıqdır | yüksək | sınaq. Keçmiş semestr hissəsi koddan oxunub |
| V4 | Dekanlıq bağlanmış cədvəldə balı tək başına 16.7-dən 50-yə qaldırdı: F keçid oldu. Əmr nömrəsi üçün yeganə şərt içində rəqəm olmasıdır. Reyestrdə yoxlanmır | orta-yüksək | sınaq. İz qalır |
| V5 | Admin qiymətləndirmə sxemini saxlayanda bütün semestrlərin bütün yekunları yenidən hesablanır. Hissəli dəyər `DEFAULTS` ilə birləşir və 6 komponent itir. 82.2 B 50.0 F oldu. Sxem geri qaytarıldıqdan sonra da 50.0 F qaldı. `grade_changes`-də iz yoxdur | yüksək | sınaq |
| V6 | Admin imtahan balı yazdı və davamiyyəti dəyişdi, hər iki sorğu 200 qaytardı. Admin müvəqqəti parol verib və MFA-nı sıfırlayıb istənilən hesaba keçə bilər. Hesab sahibi xəbər tutmur | yüksək (insayder) | yazma sınaqla. Hesaba keçmə koddan oxunub |
| V7 | Ekrandan qiymət idxalı bağlanmış cədvəlin kilidini yoxlamır və dərc olunmuş balın üzərinə yazır | orta | yalnız kod |
| V8 | Bir tələbə üçün davamiyyət düzəlişi siyahıda adı olmayan hamını "iştirak etdi" sayır. 8 tələbənin qayıbı silindi | orta | sınaq |
| V9 | Əhatəsi göstərilməyən `dept_head` qrantı bütün universitetdə düzəliş hüququ verir | aşağı-orta | yalnız kod |
| S1 | Seminar müəllimi fənnin bütün qruplarının işlərini oxuyur və qiymətləndirir (`modules/learning/repo.py:17-19`) | dərs auditi P0 sayır, ciddilik verilməyib | kod. Canlı sınanmayıb |

### 2.2 Mövcud nəzarətlər
- Tələbə tərəfindən 14 yazma API-si sınandı, hamısı 403 qaytardı.
- Başqasının fənni 404 qaytarır. Kafedra öz kafedrasından kənar fənni görmür (404).
- Müəllim yalnız öz tədris vahidinin siyahısındakı tələbələrə yazır.
- Davamiyyət 48 saatdan sonra müəllim üçün bağlanır (403). Sonra yalnız düzəliş hüququ olan şəxs səbəb göstərərək dəyişir.
- Dərc olunmuş bal səbəb göstərilmədən dəyişmir. Dəyişiklik `grade_changes`-ə yazılır: köhnə və yeni bal, kim, səbəb. Amma bu cədvəl append-only deyil (`migrations/0210:12-14`).
- İmtahan jurnalı hash zəncirindədir və append-only triggerlərlə qorunur. Zəncirin kökü e-poçtla göndərilir. `exam-verify` var.
- Audit append-only-dir və ən azı 364 gün saxlanır. Status əmrləri də append-only-dir.
- Sənəd payloadının SHA-256-sı saxlanır, amma açar yoxdur.
- CSRF qorunur: başqa origin, same-site və `null` 403, `text/plain` 415 alır. Cookie HttpOnly, SameSite, HTTPS-də Secure-dur. Bazada sessiyanın yalnız hash-ı saxlanır. CSP və nosniff var. Yükləmədə magic-byte yoxlanır.
- Sessiyaların müddət limitləri var. Prod-da bütün işçi rolları üçün MFA məcburidir. Parol ən azı 15 simvol, MFA ilə 8 simvol olmalıdır. Uğursuz girişlər məhdudlaşdırılır.
- Sillabusda dörd göz prinsipi işləyir.
- Backup şifrələnir, manifestində HMAC var. CI-da gitleaks, pip-audit və bandit işləyir. Hər route `matrix.json`-dadır.
- Repo özü bir zəifliyi qeyd edir (`0410:4`): bazanın faylına çıxışı olan şəxs triggerləri silə bilər. Auditin kənara ixracı yoxdur.

### 2.3 Əlavə ediləcək nəzarətlər

**P0, buraxılışdan əvvəl (mən):**
1. **Qiymət dəftəri zənciri `grade_events`.** Hər yazma bura düşsün: qaralama, dərc, dəyişiklik, idxal, yenidən hesablama, sxem dəyişikliyi və `final_grades`. Davamiyyət də. Hamısı hash zəncirində və append-only triggerlərlə olsun. Gündəlik kök kənara getsin: e-poçt və WORM.
2. **Bütün imtahanlar üçün cədvəl bağlansın**, kağız imtahanlar da. Bağlanma bütün sətri dondursun: semestr, imtahan və yekun. Bundan sonra dəyişiklik yalnız dekanlıq və tədris hissəsinin birgə təsdiqi ilə olsun. Əmr nömrəsi reyestrdəki əmrə bağlansın. İdxal da bu kilidə tabe olsun (V7).
3. **`integrity.check`** işə salınsın (dizaynı 2.4-də).
4. **Sxem dəyişikliyi.** Bağlanmış semestrlər yenidən hesablanmasın. Hər semestr üçün sxemin surəti saxlansın. Hissəli dəyər rədd edilsin. Dəyişiklik tədris hissəsinin təsdiqi ilə olsun. Hər yekun dəyişikliyi qeydə alınsın.
5. **Dərhal xəbərdarlıqlar** (2.4-ə baxın). Dərc olunmuş bal dəyişəndə tələbəyə mütləq bildiriş getsin.
6. S1 düzəldilsin: seminar müəllimi yalnız öz qruplarını görsün.

**P1:**
7. **Adminin səlahiyyətləri ayrılsın.** `journal.correct` admindən alınsın (bölmə 4). İşçiyə müvəqqəti parol vermək və MFA-nı sıfırlamaq ikinci adminin təsdiqini tələb etsin. Hesab sahibinə e-poçt getsin. Qiymət idxalı yalnız CLI ilə, `--by` göstərilərək və təsdiqlə aparılsın.
8. **Audit genişlənsin.** IP, sessiya, aktiv rol və sorğu ID-si yazılsın. Audit real vaxtda kənara getsin: syslog və ya object-lock. Audit ekranına filtr əlavə edilsin, indi yalnız son 200 sətir görünür.
9. **Step-up təsdiq (TOTP təkrarı):** dərc, dəyişiklik, cədvəl bağlama, rol vermə və ayarlar üçün.
10. R1 və R2 həll edilsin.
11. **Bazaya giriş məhdudlaşdırılsın.** Fayl icazələri sərtləşdirilsin, auditd qoşulsun. Hesabatlar üçün yalnız oxunan replika olsun. Oxuyan `manage.py` əmrləri bazanı `mode=ro` ilə açsın. Backuplar hər gün canlı baza ilə müqayisə edilsin.

**P2:**
12. Davamiyyət API-si ya tam siyahı, ya da yalnız dəyişikliklər qəbul etsin (V8).
13. Əhatəsiz `dept_head` və `office` qrantı qadağan edilsin, ya da açıq "university" əhatəsi tələb edilsin (V9).
14. Qiymət yazmaya limit qoyulsun. İşçi sessiyasında IP və ya cihaz dəyişəndə siqnal versin.

### 2.4 «Təhlükəsizlik yoxlayıcısı»: dizayn

Vəzifəsi: qiymət dəyişəndə bunu kimin, nə vaxt etdiyini göstərmək və saxtakarlığı sübut etmək. Dəyişikliyin qarşısını 2.3-dəki 2, 4 və 7-ci bəndlər alır. Yoxlayıcı isə baş verəni tutur.

**a) Yazma anında.** Hər `grade_events` yazısı qaydalardan keçir. Qaydaya düşən yazı üçün dərhal xəbərdarlıq gedir. Qaydalar:
- cədvəl bağlandıqdan və ya semestr bitdikdən sonra dəyişiklik;
- toplu dəyişiklik;
- iş saatından kənar dəyişiklik;
- admin və ya öz əhatəsindən kənar şəxsin etdiyi dəyişiklik;
- F-dən keçid balına dönmə;
- idxalla üzərinə yazma;
- işçiyə müvəqqəti parol verilməsi və ya MFA-nın sıfırlanması.

**b) Gündəlik tam yoxlama.** Bu, `integrity.check` işidir: gecə `periodic.py`-dən işləyir, `manage.py` ilə istənilən vaxt da işə salınır.
1. `grade_events` zəncirinin hər hash-ı yoxlanır. Append-only triggerlərin yerində olduğu yoxlanır.
2. Dünən kənara göndərilmiş kökün bugünkü zəncirdə olduğu yoxlanır.
3. `grades`-in cari vəziyyəti hadisələrin yenidən oxunması ilə tutuşdurulur. Hadisəsi olmayan yazı uyğunsuzluq sayılır.
4. Yekunlar `grades` və davamiyyətdən yenidən hesablanır və `final_grades` ilə müqayisə edilir.
5. Jurnaldakı imtahan balı imtahan zəncirindəki açıqlanmış balla müqayisə edilir. V1-i bu bənd tutur. `exam-verify` də jurnalı yoxlayır.
6. QR-lı cədvəl və transkript sənədləri cari dəyərlərlə tutuşdurulur.
7. Backup canlı baza ilə müqayisə edilir.

Nəticə `job_runs` sətrinə yazılır. Hər uyğunsuzluq sətri, şəxsi və vaxtı ilə göstərilir. 2 və 3-cü bəndlər auditin təklifini tamamlamaq üçün mənim əlavəmdir.

**c) Kənar kök.** Zəncirin gündəlik kökü bazadan kənara göndərilir: e-poçtla (SMTP) və WORM anbarına. Bazanı idarə edən şəxs bu nüsxəni dəyişə bilməz.

**Kim xəbərdar olur:**
- Tədris hissəsi (universitet səviyyəsində): bütün qiymət xəbərdarlıqları və gündəlik uyğunsuzluqlar.
- Tələbə: dərc olunmuş balı dəyişəndə.
- Hesab sahibi: hesabına müvəqqəti parol veriləndə və ya MFA sıfırlananda.
- Sizin təyin etdiyiniz təhlükəsizlik əlaqəsi: zəncir qırılanda və ya trigger itəndə (bu, mənim təklifimdir).
- Hazırkı `ops.check` yalnız infrastrukturu yoxlayır. Bu, yeni işdir.

**Saxtakarlıq necə sübut olunur:**
- Tətbiq vasitəsilə edilən dəyişiklik `grade_events`-də görünür: kim, nə vaxt, köhnə və yeni bal, səbəb, IP, sessiya.
- Bazada birbaşa dəyişiklik: cari vəziyyət hadisələrin yenidən oxunması ilə uyğun gəlmir.
- Triggerləri silib hadisələri yenidən yazmaq: zəncirin kökü kənarda saxlanan kökdən fərqlənir. Kənar kök son sübutdur.
- Sənəd səviyyəsində: QR-lı sənəd cari dəyərlə uyğun gəlmir.

**Hədd:** bazaya birbaşa müdaxiləni yoxlayıcı dayandırmır. Onu ən gec ertəsi gün aşkar edir. Ona görə 11-ci bənd də lazımdır.

---

## 3. Müəllim–tələbə prosesi

### İşləyənlər (brauzerdə 1440 və 390 px-də sınanıb)
- Müəllim mühazirə materialı yükləyir: pdf, docx, pptx, md, txt, 10 MB-a qədər. Mətn AI tutorun axtarışına düşür. Materialın yeni versiyasını yükləmək olur.
- Tələbə materialı bölmələrə ayrılmış şəkildə oxuyur və orijinalını endirir.
- Müəllim tapşırıq yaradır: ad, mətn, son tarix (dəqiqəyə qədər), bal, jurnal komponenti və gecikmə qaydası.
- Tələbə mətn və bir fayl göndərir. Qiymətlənənədək yenidən göndərə bilir.
- Müəllim göndərişləri görür, bal və rəy yazır. Bal jurnala qaralama kimi düşür.
- Testlər cəhd sayı və vaxt limiti ilə işləyir. İmtahanlar ayrıca sistemdir.
- Tətbiqdaxili bildirişlər var, hər 30 saniyədən bir yoxlanır. SMTP verilərsə, e-poçt da gedir.
- Son tarixə 24 saatdan az qalanda göndərməyən tələbələrə bir xatırlatma gedir. Bu, kodla təsdiqlənib, real icrası görülməyib.
- 390 px-də üfüqi sürüşmə yoxdur, modal pəncərələr işləyir.

### Boşluqlar
1. Tələbə bütün fənlər üzrə işlərini bir yerdə görmür. Ana səhifədə və menyuda «işlər» bölməsi yoxdur. Son tarixlər təqvimdə görünmür.
2. Tapşırığa fayl əlavə etmək, onu redaktə etmək və ya silmək olmur.
3. Tələbə yalnız bir fayl göndərə bilər: pdf, png, jpg və ya docx. Kod, zip, xlsx, pptx, Matlab və sxem faylları qəbul olunmur. Mühəndislik fənləri üçün bu, ciddi məhdudiyyətdir.
4. «Çatışmır» vəziyyəti və «kim göndərməyib» siyahısı yoxdur, yalnız say görünür.
5. Qaytarma və yenidən işləmə mərhələsi yoxdur. Bal tələbəyə dərhal görünür.
6. Qiymət və rəy tələbəyə bildirişlə çatmır.
7. Müəllim üçün «sinif» (fənn × qrup) anlayışı yoxdur. Qrup filtri və bütün fənlər üzrə yoxlama növbəsi də yoxdur.
8. Seminar müəllimi bütün qrupların işlərini görür (S1).
9. Xatırlatma bir kanalla və bir dəfə gedir. 48 saat, 2 saat əvvəl və "vaxt keçdi" xatırlatmaları yoxdur. Qeydiyyat yoxlanmır, kursdan çıxmış tələbəyə də gedə bilər. Sakit saatlar yoxdur.
10. Kurs elanları lenti (stream) yoxdur. Xəbərlər yalnız universitet səviyyəsindədir.
11. Plagiat işarəsi yoxdur. Virus yoxlaması yoxdur: docx-də makro və zip-bomba yoxlanmır.
12. Tapşırıqlar sillabusun həftə və mövzu planına bağlı deyil.
13. Materialda şəkil, video, link və mətnsiz slayd yüklənmir. Həftələr üzrə qruplaşdırma yoxdur. Ekranda «maksimum 20 MB» yazılıb, kodda hədd 10 MB-dır. Bu ekrandan müşahidədir, mənbə sətri yoxlanmayıb.
14. PWA, service worker və push yoxdur.

Qeyd: Google Classroom-da tələbə kurs materialı yükləmir, yalnız öz işini təqdim edir. Ona görə tələbənin yükləməsini çox fayllı təqdimat kimi təklif edirəm. Kurs materialını müəllim yükləyir.

### Təkliflər

| Təklif | Nə edir | Prioritet | Səy |
|---|---|---|---|
| Əhatə düzəlişi | Seminar müəllimi yalnız öz vahidinin qruplarını görür. Tapşırıq `unit_id` və ya `group_id` ilə bağlanır | P0 | S |
| Xatırlatma filtri | Xatırlatma yalnız aktiv qeydiyyatlı tələbələrə gedir (`repo.enrolled`-dəki filtrlə eyni) | P0 | S |
| «İşlərim» (tələbə) | Yeni modul `modules/classwork/`. `GET /api/me/work?status=&course=` tapşırıqları, testləri və imtahanları qaytarır. Vəziyyətlər: gözləyir, göndərilib, gecikib, qiymətlənib, çatışmır. Ana səhifədə «Bu həftənin son tarixləri» kartı. Son tarixlər təqvimə əlavə olunur (`/api/schedule`) | P1 | M |
| Fayl təqdimatı | Bir neçə fayl (`submission_files`), 25 MB-a qədər. zip, xlsx, pptx, .py, .c, .m və şəkillər qəbul olunur. Magic byte və uzantı yoxlanır, fayl yalnız endirilir (`attachment`). Zip-bomba və makro (`vbaProject.bin`) yoxlanır, nəticə `files.scan`-a yazılır. Kənar skaner qoşulana qədər «yoxlanılmayıb» etiketi qalır. Tələbə ilə müəllim arasında şəxsi şərh zənciri (`submission_comments`) | P1 | S («İşlərim» ilə birgə) |
| Qiymət və rəy bildirişi | Qiymətləndirmə zamanı tələbəyə `notify` göndərilir | P1 | S |
| «Siniflərim» (müəllim) | Hər kart bir fənn × qrupdur (yarımqrup da). Kartda yoxlanılmamış, gecikmiş və göndərməyənlərin sayı, ən yaxın son tarix. Sürətli qiymətləndirmə: növbəti işə keçid, klaviatura qısayolları. «Kim göndərməyib» siyahısı və «xatırlat» düyməsi. Tapşırığa fayl əlavə etmək, redaktə, son tarixi uzatmaq (qrup üzrə də), silmək və qaytarmaq | P1 | M-L |
| Son tarix push bildirişi | Aşağıya baxın | P1 | M |
| Sillabusa bağlama | Tapşırıq və material sillabusun həftə və mövzu planına bağlanır | P2 | M |
| Təkrar istifadə | Keçən semestrin tapşırığını köçürmək (sillabus köçürmə modeli ilə) | P2 | S-M |
| Plagiat işarəsi | Eyni sha256 və ya `engine.similarity` ilə mətn yaxınlığı. Yalnız müəllimə işarədir, qərar vermir, baxışı insan edir | P2 | S-M |
| Rubrika | Komponentin maksimum balına uyğun meyarlar cədvəli | P2–P3 | M |
| Kurs elanları | Hər sinif üçün elan lenti | P2 (mənim təklifim) | qiymətləndirilməyib |

Lazım deyil: sinif kodu, çünki qeydiyyat rəsmidir. Valideyn xülasəsi hüquqi baxışdan əvvəl əlavə edilməməlidir.

Hər yeni funksiya üçün lazımdır: miqrasiya, `matrix.json`, `INVENTORY` və `data-inventory.md`, üç dildə i18n, a11y siyahısı.

### Son tarix push bildirişi: seçilmiş variant

**Seçim: Variant 1.** VAPID imzası (P-256 ECDSA) standart kitabxana ilə yazılır, push isə məzmunsuz göndərilir. Push yalnız "yenilik var" deyir. Service worker mətni sessiya ilə `/api/notifications`-dan götürüb göstərir.

**Niyə:**
- Sıfır asılılıq qaydası pozulmur.
- RFC 8291 yük şifrələməsi lazım olmur. Standart kitabxanada P-256 yoxdur.
- Mətn push xidmətindən keçmir, ona görə məlumat sızması riski azdır.

**Çatışmazlıqları:**
- Təmiz Python-da imza yavaş ola bilər: təxminən yüzlərlə ms, ölçülməyib. Əvvəlcə ölçmək lazımdır.
- Mənim qeydim (auditdə yoxdur): VAPID imzası hər push üçün yox, hər push xidməti üçün 24 saata qədər təkrar istifadə oluna bilər. Bu, sürət riskini azalda bilər.
- iOS-da push yalnız ana ekrana quraşdırılmış PWA-da işləyir.

**Ehtiyat plan:** ölçmə pis nəticə versə və ya iOS tələbi sərt olsa, Variant 2-yə, yəni `cryptography` paketinə keçirik. Bu, sizin qərarınızla olur.

**İndilik kənarda qalanlar:** Telegram üçüncü tərəf kanalıdır və razılıq tələb edir, sonra əlavə kanal ola bilər. SMS pulludur və operatorla müqavilə tələb edir.

**Lazım olanlar:** `manifest.webmanifest` və `sw.js` (S), `push_subscriptions` cədvəli, `/api/push/subscribe`, məlumat inventarına əlavə, `comms` seçimlərinə `push` kanalı.

**Nə vaxt göndərilir:**
- Son tarixdən 48, 24 və 2 saat əvvəl, yalnız göndərməyənlərə.
- Son tarixdə: "vaxt keçdi, göndərilməyib".
- Yeni son tarix, qiymət və ya rəy olanda dərhal.
- Hər bildiriş bir dəfə gedir (`_once` açarı).

Sakit saatlar (məsələn 22:00–08:00) istifadəçinin ayarıdır. Mənim düzəlişim: xatırlatma son tarixdən sonraya keçirilmir, sakit saatlardan əvvələ çəkilir. E-poçt kanalı qalır.

---

## 4. Sizin qərarınız lazım olanlar

1. **`cryptography` paketinə istisna.**
   - (a) Yox: push Variant 1 ilə qurulur, TOTP sirləri açıq qalır (R1 qəbul edilmiş risk olaraq qalır).
   - (b) Bəli, tək istisna kimi: tam push və TOTP şifrələməsi sadələşir.
   - Tövsiyə: indi (a). Variant 1-in ölçməsi pis çıxsa, (b)-yə keçək. Onda R1 də həll olunar.
2. **Admin qiymət yaza bilsinmi?**
   - (a) `journal.correct` admindən tam alınsın. Qiyməti yalnız akademik rollar düzəltsin.
   - (b) Break-glass rejimi: ikinci təsdiq və dərhal xəbərdarlıq.
   - Tövsiyə: (a), çünki admin texniki roldur. Hər iki halda müvəqqəti parol və MFA sıfırlaması ikinci adminin təsdiqini tələb etsin, hesab sahibinə e-poçt getsin.
3. **Bağlanmış cədvəldən sonra düzəlişi kim təsdiqləyir?**
   - (a) Dekanlıq və tədris hissəsi birgə, əmr reyestrdə olmalıdır.
   - (b) Yalnız tədris hissəsi.
   - Tövsiyə: (a). Kağız imtahanların cədvəlini kim və nə vaxt bağlayır? Mənim tövsiyəm: dekanlıq, imtahan sessiyasının sonunda.
4. **Hosting yeri:** AzTU məlumat mərkəzi, yoxsa AzInTelecom? Şərtlər: server ölkədə olmalı, ikinci backup hostu və kənar monitor olmalıdır. Tövsiyə: bu şərtləri ən tez təmin edən. Texniki fərqi auditlər qiymətləndirməyib.
5. **Tək server, HA yoxdur.**
   - (a) Pilot üçün riski yazılı qəbul etmək.
   - (b) Ehtiyat serveri maliyyələşdirmək.
   - Tövsiyə: pilot üçün (a). 10 000 istifadəçiyə keçməzdən əvvəl hədəf serverdəki yük testinə görə yenidən baxaq.
6. **Buraxılışda xarici LLM.**
   - (a) Söndürülür, oflayn mühərrik işləyir.
   - (b) Açılır: versiyalı razılıq, provayder və ölkə göstərilməklə.
   - Tövsiyə: (a). Hüquqşünasın razılıq barədə yazılı rəyi və LLM-in harada işləyəcəyi bəlli olana qədər söndürülü qalsın.
7. **Sənədlərin hüquqi statusu.**
   - (a) "Pilot, hüquqi qüvvəsi yoxdur" etiketi qalır, kağız sənəd rəsmi olaraq qalır.
   - (b) ASAN İmza inteqrasiyası (L, üçüncü tərəfdən asılı).
   - Tövsiyə: buraxılışda (a).
8. **Birinci gün hansı inteqrasiyalar lazımdır?** Siyahı: ASAN İmza/SİMA, mygov ID, TMİS, ödəniş, yataqxana, kitabxana. Tövsiyə: heç biri. TMİS üçün fayl ixracı kifayətdir.
9. **Qeyd sahibi üçün A variantı:** köhnə sistem T1-ə qədər əsas qalır. Hazırda susmaya görə qüvvədədir. Tövsiyə: təsdiqləyin.
10. **Tələbə nə yükləyə bilər?**
    - (a) Yalnız öz işini təqdim edir: çox fayl və şərh. Classroom-da da belədir.
    - (b) Üstəlik moderasiyalı tələbə paylaşımı.
    - Tövsiyə: indi (a), (b) sonra P3 kimi.
11. **Virus yoxlaması.**
    - (a) Standart kitabxana ilə yoxlamalar və «yoxlanılmayıb» etiketi.
    - (b) İT-nin ayrıca skaner xidməti. Tətbiqin içində asılılıq yaranmır.
    - Tövsiyə: indi (a), İT imkan verəndə (b).
12. **Parolun bərpa yolu.**
    - (a) SSO ilə.
    - (b) E-poçt linki, işçilər üçün üstəlik MFA.
    - Tövsiyə: `sso.aztu.edu.az` OIDC dəstəkləyirsə (a), dəstəkləmirsə (b).
13. **Penetrasiya testinin vaxtı.** Tövsiyə: ASVS Level 2 testini P0 qiymət düzəlişlərindən sonra sifariş edin. Əks halda test artıq məlum zəiflikləri təkrar tapar.

---

## 5. Yoxlanmayanlar və risk

**Yoxlanmayanlar:**
- Mən heç nəyi özüm sınamamışam. Bu cavab üç auditin xülasəsidir.
- Təhlükəsizlik: V7 və V9 yalnız koddan oxunub. Adminin başqa hesaba keçməsi (V6) sınanmayıb. Dekanlığın başqa fakültəyə çıxışı, prod rejimi, SSO, imtahan zəncirinin kökünün e-poçtla getməsi, backup bərpası və XSS sınanmayıb.
- Prod: auditor nə tətbiqi, nə testləri işə salıb. Performans rəqəmləri sənədlərdən götürülüb, yenidən ölçülməyib. OIDC-nin `sso.aztu.edu.az` ilə işləməsi yoxlanmayıb.
- Dərs prosesi: xatırlatma işinin real icrası, SMTP, push, təmiz Python-da P-256 sürəti, 120 tələbəli siyahı, qaranlıq rejim və axe yoxlanmayıb. S1 canlı sınanmayıb. Səy qiymətləri kodun oxunmasına əsaslanır, ölçülməyib.
- Auditlər arasında ziddiyyət var: prod auditi qiymət müdafiəsini "var" saymışdı. Mən sınaqlı təhlükəsizlik auditinin nəticəsini əsas götürdüm.

**Risk:**
- Ən böyük risk: admin və ya bazaya çıxışı olan şəxs qiyməti dəyişə bilər və bunu heç bir iş tutmur. `grade_changes` və `final_grades` zəncirdə deyil.
- V5: sxemin bir dəfə saxlanması bütün semestrlərin yekunlarını dəyişə bilər. Sxemi geri qaytarmaq yekunları bərpa etmir. P0 düzəlişinə qədər prod-da qiymətləndirmə sxemi ekranına toxunmayın.
- Kritik yol sizin verəcəyiniz məlumatlardır: server, T0, əlaqələr. Prod auditinə görə texniki bloklayıcı yox idi. İndi P0 qiymət düzəlişləri də bloklayıcıdır.