# Zəka Radar — 3 dəqiqəlik demo

**Zəka Radar** universitetin artıq topladığı məlumatlardan (davamiyyət, cari ballar, testlər, AI tutorla iş) dərsdən
yayınan və geri qalan tələbəni **həftələr əvvəl** tapır, riskin **səbəbini izah edir** və müəllimə bir kliklə
**mühazirəyə istinad edən dəstək planı** hazırlamağa imkan verir. Tələbə risk balını yox, yalnız dəstək addımlarını görür.
Addımlar onun tutordakı real fəaliyyətindən avtomatik qeyd olunur, rəhbərlik isə planların nəticəsini ölçür.

Niyə bu funksiya: tələbə itkisi universitet üçün həm maliyyə, həm də reputasiya itkisidir. Mövcud həllər adətən
qara qutu bal göstərir. Zəka hər balı sübutla izah edir, qərarı insana saxlayır və müdaxiləni elə həmin platformada
(AI tutor, materiallar, e-xidmətlər) icra edir. Bu, demoda üç dəqiqədə görünən tam dövrədir: **aşkarla → izah et → kömək et → ölç**.

---

## 1. İşə salmaq (bir əmr)

İnternet və əlavə paket lazım deyil. Hər başlanğıcda demo məlumatları bugünkü tarixə görə sıfırdan yaradılır.

| Mühit | Əmr | Sonra açın |
|---|---|---|
| Docker | `docker compose -f infra/compose.demo.yml up --build` | http://localhost:5070/?demo=1 |
| macOS / Linux (Python 3.10+) | `./demo.sh` | brauzer özü açılır |
| Windows (Python 3.10+) | `demo.bat` (iki dəfə klikləyin) | brauzer özü açılır |
| İstənilən OS, əl ilə | `python backend/run.py --reset --port 5070` | http://127.0.0.1:5070/?demo=1 |

- Başqa port: `PORT=8080 ./demo.sh` və ya `infra/compose.demo.yml`-də `"127.0.0.1:8080:5070"`.
- Docker-də port yalnız bu kompüterdə (127.0.0.1) açılır və giriş kodu tələb olunmur. Şəbəkədən əlçatan serverdə
  `ZEKA_ACCESS_CODE` təyin edin (`infra/compose.demo.yml`-dəki qeydə baxın; real yerləşdirmə: `docs/runbooks/deploy.md`): kodsuz `backend/run.py --host 0.0.0.0` başlamır.
- Dayandırmaq: `Ctrl+C` (Docker-də `docker compose -f infra/compose.demo.yml down`).
- `?demo=1` ünvanı təqdimat panelini avtomatik başladır; ingiliscə təqdimat üçün `?lang=en&demo=1`, rusca üçün `?lang=ru&demo=1`. Giriş səhifəsində **“3 dəqiqəlik demo ssenarisi”** düyməsi
  və profil menyusunda eyni adlı bənd də var.

## 2. Təqdimat paneli necə işləyir

Sol aşağı küncdə (mobil ekranda aşağıda) panel açılır. Hər addımda: rol, ekran, **nə deyəcəyiniz** və **nəyə
klikləyəcəyiniz**. **“Növbəti”** düyməsi lazım olan rola keçir, səhifəni açır və göstəriləcək hissəni vurğulayır.
Taymer keçən vaxtı göstərir. Panel dil seçiminə uyğun azərbaycan, ingilis və ya rus dilindədir.

## 3. Ssenari (≈ 2:45)

| # | Rol | Ekran | Deyin | Edin | Vaxt |
|---|---|---|---|---|---|
| 1 | Rəhbərlik | Pilot paneli → **Zəka Radar** kartı | Universitet tələbəni adətən imtahandan sonra itirir. Zəka mövcud məlumatları birləşdirib riski həftələr əvvəl göstərir. | Kartdakı rəqəmləri göstərin: yüksək risk, diqqət siyahısı, planlardan sonra riski azalanlar (2/2, orta −27 bal). | 0:20 |
| 2 | Müəllim (Dos. Rauf Əliyev) | **Zəka Radar** | 120 tələbə risk balına görə sıralanır. Rəngli zolaq balın səbəbləri, “Niyə?” sütunu faktlardır. | Siyahının başındakı **Murad Hüseynovu** göstərin. | 0:20 |
| 3 | Müəllim | Murad-ın profili | Son 4 dərsə gəlməyib, test 67% → 25%, Kirxhof qanunu üzrə dəfələrlə sual verib. Söhbətlərin mətni göstərilmir — yalnız mövzu və say. | “Riskin dinamikası” qrafiki: bir həftə əvvəl hər şey normal görünürdü. | 0:25 |
| 4 | Müəllim | Dəstək planı pəncərəsi | AI planı müəllimin öz mühazirələrindən qurur: mövzunu təkrar, məşq, dərsə qayıdış, konsultasiya. Qərarı insan verir. | Mənbə işarəsinə klikləyib mühazirə hissəsini göstərin, sonra **“Tələbəyə göndər”**. Panel özü növbəti addıma keçir. | 0:30 |
| 5 | Tələbə (Murad) | **Dəstək planım** | Murad risk balını görmür — müəlliminin addımlarını görür; hər addım mühazirəyə istinad edir. | “Növbəti”. | 0:15 |
| 6 | Tələbə | AI tutor (İzah rejimi) | Tutor cavabı mühazirəyə istinadla verir; bu fəaliyyət planda avtomatik qeyd olunur. | Cavabdakı **[1]** işarəsinə klikləyin, sağda mənbə açılır. | 0:20 |
| 7 | Tələbə | Dəstək planım | Birinci addım özü tamamlandı — müəllim heç nəyi əl ilə yoxlamır. | İstəsəniz “Məşqə başla” → cavab **B** (yükün saxlanması) → ikinci addım da qeyd olunur. | 0:15 |
| 8 | Rəhbərlik | Zəka Radar (bütün fənlər) → **Planların təsiri** | Rəhbərlik bütün fənlər üzrə riski, planları və nəticəni görür. Təklif: bir fakültədə bir semestrlik pilot. | Murad-ın yeni planı “Ölçülür” kimi görünür (nəticə 7 gündən sonra ölçülür). **“Bitir”.** | 0:20 |

**Əlavə (sual gələrsə, 30 san.):** “Model necə işləyir” kartı — çəkilər (davamiyyət 30, qiymətləndirmə 30, anlayış
boşluğu 25, aktivlik 15), hədlər (yüksək ≥ 50, diqqət ≥ 30) və prinsiplər. **Lalə Kərimova**nın profilində 4 üzrlü
qayıb var, amma riski 0-dır: üzrlü qayıblar heç vaxt sayılmır.

## 4. Demo hekayələri (sintetik məlumat)

| Tələbə | Səviyyə | Hekayə |
|---|---|---|
| Murad Hüseynov | Yüksək | Son 4 dərsə gəlməyib (daha 2 fəndə də qayıb), testlər düşür, Kirxhof qanunu üzrə boşluq. |
| Elnur Səfərov | Diqqət | Bütün dərslərdədir, tutordan çox soruşur, amma testlərdən kəsilir (dəyişən cərəyan). |
| Nərmin Abbasova | Diqqət | Semestrin əvvəlində fəal idi, həftələrdir tutora yazmır, test cəhdi yoxdur. |
| Fidan Musayeva | Plan açıqdır | 2 həftə əvvəl plan göndərilib; 4 addımdan 3-ü real fəaliyyətdən qeyd olunub; risk 49 → 17. |
| Kamran Babayev | Plan tamamlanıb | Semestrin əvvəlində plan, indi normal həddə; risk 34 → 12. |
| Lalə Kərimova | Normal | 4 qayıb həkim arayışı ilə üzrlüdür — riskə təsir etmir. |

Qalan 114 tələbə təsadüfi, lakin realist paylanma ilə yaradılır (bütün fənlər üzrə ≈ 6 yüksək risk, ≈ 30 diqqət).

## 5. Təkrar demo və problemlərin həlli

- **Təkrar göstərmək:** serveri yenidən başladın (`./demo.sh`, `demo.bat` və Docker hər dəfə sıfırlayır) və ya
  `python backend/run.py --reset`. Admin rolunda “Demo məlumatlarını sıfırla” düyməsi də var.
- **Panel “Demo hekayəsi tapılmadı” deyir:** baza köhnədir — yuxarıdakı sıfırlamanı edin.
- **Murad üçün plan pəncərəsi açılmır:** plan artıq göndərilib (demo ikinci dəfə keçirilir) — sıfırlayın.
- **Port məşğuldur:** `PORT=5080 ./demo.sh` və ya `python backend/run.py --reset --port 5080`.
- **Brauzer köhnə versiyanı göstərir:** səhifəni `Ctrl+Shift+R` ilə yeniləyin.
- Panel yalnız brauzer sessiyasında saxlanılır; bağlamaq üçün paneldəki ✕.

## 6. Dürüstlük qeydləri

- Bütün tələbə məlumatları sintetikdir; ekranda “Pilot · sintetik məlumat” nişanı var.
- Model şəffaf qayda əsaslı baldır, öyrədilmiş qara qutu deyil. Çəkilər və hədlər pilotda real məlumatla
  kalibrlənməlidir (məsələn, əvvəlki semestrlərdə akademik borcla nəticələnən halların proqnozlaşdırılması ilə).
- “Planların təsiri” bu demoda iki planın sintetik nəticəsidir; real effekt nəzarət qrupu ilə ölçülməlidir.
- AI mühərriki oflayn işləyir. `config.json` və ya `AZTU_LLM_*` mühit dəyişənləri ilə real LLM qoşulsa, tutor
  cavabları LLM-dən gəlir; Radar balı LLM-dən asılı deyil.

## 7. Texniki xülasə

| Hissə | Fayl |
|---|---|
| Risk modeli, izah, plan, avtomatik irəliləyiş, təsir | `backend/zeka/legacy/radar.py` |
| API | `backend/zeka/legacy/r_radar.py`: `GET /api/radar`, `GET /api/radar/student/{id}`, `POST /api/radar/student/{id}/plan` (`preview: true` ilə önizləmə), `POST /api/interventions/{id}/status`, `GET /api/student/plans`, `POST /api/student/plans/{id}/steps` |
| Demo hekayələri | `backend/zeka/legacy/radar_seed.py` |
| UI | `frontend/js/radar.js`, `frontend/css/m-radar.css` |
| Təqdimat paneli | `frontend/js/demo.js` |
| Testlər | `python -m pytest tests/integration/test_radar.py` (26 Radar testi) |

Rollar: müəllim yalnız öz fənlərini görür; dekanlıq və rəhbərlik hamısını; rəhbərlik yalnız oxuyur. Tələbə
`/api/radar`-a giriş ala bilmir və öz planında risk balını görmür. Plan göndərilməsi audit jurnalına yazılır.

## 8. Əlavə demo: semestr cədvəli avtomatik qurulur (≈ 3 dəq.)

Demo cari semestrdən sonrakı semestri də yaradır (2026-cı ilin payızında: **2027-Y, 2026/2027 tədris ili · yaz
semestri**, 15.02.2027-dən 15 həftə). Orada yalnız tədris vahidləri var: hər axının mühazirəsi, hər qrupun
məşğələsi, hər yarımqrupun laboratoriyası, saatları və otaq tələbləri. Əl ilə yazılmış cədvəl sətri yoxdur.
İT-25-1 və İT-25-2 I növbədədir (1–4-cü cütlər), KM-25-1 II növbədə (5–7-ci cütlər). Beş müəllimin məşğulluq vaxtını
dekanlıq artıq təsdiqləyib; Rauf Əliyevin vaxtları demoda daxil edilir. Universitetin dərs tarixləri, zəng cədvəli və
saatların həftələrə bölgü qaydası demoda təsdiqlənib: layihə ayar addımı olmadan dərc olunur.

| # | Rol | Edin |
|---|---|---|
| 1 | Müəllim (Rauf Əliyev) | **Məşğulluq vaxtlarım** (semestr özü 2027-Y seçilir) → bir neçə xananı məşğul qeyd edin → **Saxla** → **Cədvəlim tamdır: dekanlığa təsdiqə göndər**. |
| 2 | Dekanlıq (Nigar Rzayeva) | **Fakültə cədvəli** → müəllimlər siyahısında Rauf Əliyevin cədvəli təsdiq gözləyir, qalan beşi təsdiqlənib → cədvəli açın → **Təsdiq et**. |
| 3 | Tədris hissəsi (Səadət Hacıyeva) | **Cədvəl qurucusu** → **Hazırlıq**: dayandıran bənd yoxdur → **Hesablama və layihələr** → Növ: «Cədvəlin qurulması» → **Başlat**. Layihə dövri işdə hazırlanır: adətən 30 saniyəyədək gözləmə, sonra bir neçə saniyə hesablama. |
| 4 | Tədris hissəsi | Layihəni açın: hər qrup, müəllim və otaq üzrə həftəlik cədvəl. 46 dərsin hamısı yerləşib, sərt pozuntu 0: axın mühazirəsi 60–120 yerlik zalda, qrup məşğələsi bütün qrupu tutan otaqda (auditoriyada, 40 nəfərdən böyük qrup üçün kiçik zalda), laboratoriya yarımqrupla öz növündə; bir fənnin mühazirəsi və məşğələsi eyni gündə deyil; müəllimin məşğul vaxtına dərs qoyulmur. |
| 5 | Tədris hissəsi | Layihədə **Dərc et** (qüvvəyə minmə tarixi semestrin ilk günüdür, yerləşdirilməyən dərslərin sayı 0, səbəbi yazın). Dərc dövri işdə bitir; müəllim və tələbələrə bildiriş gedir. Cari semestrin cədvəlinə toxunulmur. |

Ölçmə (4 vCPU-lu inkişaf maşını): 50 000 addımlıq hesablama 3–4 s, səhifənin standart 20 000 addımı 1,5 s. Render-in
pulsuz planında CPU-nun onda biri var: demo bazası bir dövri iş addımına 60 s verir ki, hesablama bir addımda bitsin.

## 9. Əlavə demo: sillabus layihədən dərcə və QR yoxlamasına (≈ 4 dəq.)

ELM-2105 «Elektrik dövrələrinin nəzəriyyəsi» fənninin mühazirə materialları var, sillabusu isə yoxdur. Fəndə bal artıq
yazılıb. Mətni yalnız fənnin rəhbər müəllimi dəyişir. Kafedra, dekanlıq və tədris hissəsi bölməyə şərh yazır, amma
mətni redaktə etmir.

| # | Rol | Edin |
|---|---|---|
| 1 | Müəllim (Rauf Əliyev) | **Sillabus** → ELM-2105 → **Layihə hazırla**. Nəticələri mühazirə başlıqlarından qurulur, kollokvium öz həftəsinin fəaliyyətidir. **Yoxlama siyahısı**nda «Blok» sətri varsa, ona klikləyin: sahə açılır. Düzəldin → **Yeni versiya kimi saxla**. Blok qalmayanda **Təsdiqə göndər** açılır. |
| 2 | Dekanlıq (Nigar Rzayeva) | **Sillabus icmalı** → ELM-2105 sətri → oxu ekranı → **Rəy şərhləri**: bölmə «Həftəlik plan», mətn → **Şərh yaz**. Müəllim bildiriş alır və redaktorda **Həll olundu** düyməsini basır. |
| 3 | Müəllim | **Təsdiqə göndər**. Göndərilən versiya dəyişmir; yeni saxlama yeni versiyadır. |
| 4 | Kafedra müdiri (Vüsal Məmmədzadə) | **Sillabus təsdiqi** → **Bax**: fərq, yoxlama siyahısı, açıq şərhlər. **Geri qaytar** (şərhlə) müəllimə qayıdır. **Sillabusu təsdiqlə** pəncərəsində kafedra iclasının protokolunun nömrəsi və tarixi yazıla bilər: çapda görünür. |
| 5 | Tədris hissəsi (Səadət Hacıyeva) | **Sillabus təsdiqi** → **Bax**. Fəndə bal olduğu üçün icazə qutusu görünür: işarələyin, səbəbi şərhdə yazın (audit jurnalına düşür) → **Dərc et**. |
| 6 | Tələbə (Aysel Məmmədova) | Fənnin səhifəsi → **Sillabus**. Çap olunan sənəddə Azərbaycan dilində etiketlər, təsdiq bloku, QR və doğrulama kodu var. QR-i telefonla oxuyun: `/verify/syllabus/<kod>` girişsiz açılır və yalnız status və metadatanı göstərir. Sonrakı versiya dərc olunanda köhnə kod «Sillabus əvəzlənib» deyir. |
| 7 | Tədris hissəsi | **Sillabus icmalı** → semestr 2027-Y → **Layihələri hazırla**. Eyni kodla əvvəlki semestrdə dərc olunmuş sillabus varsa, köçürülür. Materialı olmayan fənnin (məsələn ELM-2206) müəllimi «Sillabus üçün məzmun lazımdır» bildirişi alır. Cavab layihə alacaq və məzmun gözləyən fənləri ayrıca sayır. İş bitəndə tədris hissəsi nəticə bildirişi alır, ELM-2206 icmalda «Məzmun gözlənilir» olur. Düyməni təkrar bassanız, o fənn yenidən növbəyə yazılmır. |

Dürüstlük qeydi: elektron imza (ASAN İmza / SİMA) hələ yoxdur. Prod-da çap «Elektron imza ilə təsdiqlənməyib», demoda
«DEMO» damğası daşıyır. Avtomatik gəzinti: `tests/e2e/syllabus_walk.js`, nəticəsi `docs/review/syllabus-walk-2026-12.md`.

## 10. Əlavə demo: qiymətlərin bütövlüyü (≈ 4 dəq.)

Demo cari semestrdən əvvəlki **yay məktəbini** (2025/2026 tədris ili, iyul–avqust, altı həftə) və orada bir intensiv kurs
yaradır: **ELM-2190 Elektrik ölçmələri (intensiv kurs)**, KM-25-1 qrupu, müəllimi Vüsal İsmayılov. Bütün balları dərc olunub,
qrupun qiymət cədvəlini müəllim təhvil verib, dekanlıq bağlayıb (QR-lı sənəd, bütün xanalar kilidli). Cari semestrin qaydaları
dondurulmur: cədvəl yalnız yay məktəbinin sxemini saxlayır. Apellyasiya komissiyası Ülviyyə Məmmədovanın imtahan işini yenidən yoxlayıb:
müəllim reyestrdəki **№ 214/A** əmrinə əsasən düzəliş istəyib (İmtahan 18 → 24), dekanlıq təsdiqləyib, sorğu tədris
hissəsini gözləyir. Reyestrdə iki əmr var (198/Ü və 214/A), **Bütövlük** səhifəsində iki xəbərdarlıq (bağlanmış cədvələ aid iki
əməl: müəllimin sorğusu və dekanlığın təsdiqi). Hamısı tətbiqin öz xidmətləri ilə yazılıb: qiymət dəftərində hər addımın
hadisəsi var, `python backend/manage.py integrity-check` təmizdir.

| # | Rol | Edin |
|---|---|---|
| 1 | Dekanlıq (Nigar Rzayeva) | **Qiymət cədvəlləri** → semestr: yay məktəbi → ELM-2190 · KM-25-1 · «Bağlanıb» → **Aç**: dondurulmuş sətirlər. **Sənəd** QR-lı cədvəli açır. Xanalar yalnız oxunur: bağlanmış cədvəldə balı nə müəllim, nə dekanlıq, nə administrator dəyişir. |
| 2 | Tədris hissəsi (Səadət Hacıyeva) | **Akademik qeyd** → **Düzəlişlər**: sorğu, əmr, səbəb, köhnə və yeni bal → **Tətbiq et**. Yekun F-dən E-yə keçir, köhnə QR sənəd «əvəz olunub» olur, yenisi verilir, tələbəyə bildiriş gedir (balsız). Prod-da bu addım autentifikator kodu istəyir. |
| 3 | Tədris hissəsi | **Bütövlük** → **Xəbərdarlıqlar**: indi dördüncü də var: «Yekun qiymət kəsrdən keçid qiymətinə dəyişdi». Birini açıb qeydlə **Qəbul et**. **Dəftər** → Fənn: ELM-2190: təhvil, bağlama, kilid, düzəliş, yekun; hər sətirdə kim, hansı rolda, nə vaxt, köhnə və yeni dəyər. |
| 4 | Administrator | **Universitet ayarları** → Qiymətləndirmə → keçid balını dəyişib saxlayın: dəyişiklik qüvvəyə minmir, tədris hissəsinə **təklif** gedir. **Audit jurnalı** → Əməliyyat: «Rədd edilmiş yazı cəhdi»: rədd edilmiş hər yazı cəhdi (kim, hansı rolda, sorğu ID-si, cavab) burada qalır, administratorun bal və ya davamiyyət yazmaq cəhdi də. |
| 5 | Tədris hissəsi | **Akademik qeyd** → **Sxem təklifləri**: administratorun təklifi → **Rədd et** (və ya **Təsdiqlə**: yalnız hələ balı dərc olunmamış semestrə aiddir). |
| 6 | Tədris hissəsi | **Akademik qeyd** → **Semestrin bağlanması** → semestr: yay məktəbi → **Semestri bağla**: bütün cədvəlləri bağlıdır. Bundan sonra yay məktəbinin balı yalnız əmrli düzəlişlə dəyişir. |
| 7 | Terminal | `python backend/manage.py integrity-check` → «CLEAN». Müdaxilə məşqi: `docs/runbooks/integrity.md` «Müdaxilə məşqi». |

## 11. Əlavə demo: sinif işi, «İşlərim» və «Siniflərim» (≈ 4 dəq.)

Demo «Elektrik dövrələrinin nəzəriyyəsi» (ELM-2105) fənnində tapşırıqları hər vəziyyətdə yaradır. Mənbə
`content/classwork.json`-dur, səpən `classwork.service.seed_demo`-dur. Yaradılanlar:

- dərc olunmuş beş tapşırıq: biri rubrikalıdır, biri bu həftəyə düşür;
- planlı qaralama: iki gündən sonra özü dərc olunacaq;
- 120 tələbənin təhvilləri: hər vəziyyətdə, bəziləri gecikib;
- yenidən işləməyə qaytarılmış işlər;
- müəllimin sinif elanı;
- iki tələbənin bir-birinə çox oxşayan referatı.

Ballar jurnala qaralama kimi düşür. Zəka Radar hekayələrinin tələbələrinin işləri qiymətləndirilməyib: Radar hekayəsi
dəyişmir.

| # | Rol | Edin |
|---|---|---|
| 1 | Tələbə (Aysel) | Əsas səhifə: «Bu həftənin son tarixləri» kartında ev tapşırığı var. **İşlərim** beş vəziyyəti göstərir. «Görüləcək»də ev tapşırığı və yenidən işləməyə qaytarılmış «Laboratoriya işi 2» var. «Çatışmır»da referat var. «Göndərilib»də Kirxhof işi var: qiymətlənib, amma bal görünmür, çünki iş hələ qaytarılmayıb. «Qaytarılıb»da «Laboratoriya işi 1» balı və rəyi ilə var. |
| 2 | Tələbə | «Laboratoriya işi 2»-ni açın: müəllimin qeydi və yeni son tarix görünür. Mətn yazın, fayl əlavə edin, **Yeni versiyanı təhvil ver**. Qəbz görünür. Müəllimə şəxsi şərh yazın. |
| 3 | Müəllim (Rauf Əliyev) | **Siniflərim**: hər qrupun kartında yoxlanılmamış, çatışmayan, gecikmiş və qaytarılmamış işlərin sayı var. **Yoxlama növbəsi**ndə ən köhnə iş birinci gəlir. |
| 4 | Müəllim | «Hesablama işi: Kirxhof qanunları» → **Qiymətləndir**: rubrikada səviyyələri seçin, bal özü hesablanır. Balı əl ilə dəyişsəniz səbəb sahəsi açılır. **Saxla və növbəti** (J/K, Ctrl+Enter). Sonra **Hamısını qaytar**: tələbələr balı indi görür və bildiriş alır (bildirişdə yalnız fənnin kodu var: nə bal, nə tapşırığın adı). Qaytarılmış işin balını dəyişəndə jurnaldakı bal dərc olunubsa, səbəb sahəsini doldurun (ən azı 10 simvol). |
| 5 | Müəllim | «Referat»ın status səhifəsində iki iş «oxşarlıq» nişanı daşıyır. İşi açın: «Oxşarlıq işarəsi, qərar deyil» qutusu digər tələbənin adını göstərir. Tələbə bu işarəni heç yerdə görmür. |
| 6 | Müəllim | «Kurs layihəsinin planı» qaralamadır: **Dərc et** basın, tələbələr bildiriş alır. Bir sinifdə **Əvvəlkindən köçür** ilə öz tapşırığınızı yeni son tarixlə qaralama kimi köçürün. Rubrikası, faylları və həftəsi də köçür. |
| 7 | Müəllim | Status səhifəsində çatışmayan tələbələri seçin, **Xatırlat**. Bir tələbəyə 12 saatda bir dəfə gedir. |
| 8 | Kafedra müdiri | **Kafedranın sinifləri**: kafedranın fənləri yalnız saylarla görünür. Tələbə adı, iş, bal və işarə yoxdur. |
| 9 | İstənilən rol | **Profil → Bildirişlər**: kanalları növ üzrə seçin, sakit saatları qurun, **Bu cihazda bildirişləri aç**. Push yalnız HTTPS-də və ya `localhost`-da işləyir. iOS-da portal ana ekrana əlavə olunmalıdır. |

Bilinməli: fayllar yalnız növünə görə yoxlanır, antivirusla yoxlanmır, ona görə «yoxlanılmayıb» kimi göstərilir. Oxşarlıq
işi iki dəqiqədən bir işləyir: yeni təhvilin işarəsi dərhal yaranmır.

## 12. Əlavə demo: mesajlar, sinif söhbəti və qəbul saatları (≈ 4 dəq.)

Demo yazışmanı `content/messaging.json`-dan yaradır. Səpən `messaging.service.seed_demo` və
`qa.office_hours.seed_demo`-dur. Heç bir bildiriş, e-poçt və push yaranmır. Yaradılanlar:

- Aysel ilə Rauf Əliyev arasında yazışma: Aysel son mesajı yazıb, müəllim onu hələ oxumayıb;
- Aysel ilə Leyla Həsənova arasında yazışma: hamısı oxunub;
- kafedra müdiri Vüsal Məmmədzadə ilə Rauf Əliyev arasında yazışma;
- ELM-2105 · İT-25-1 sinif söhbəti: müəllimin elanları, tələbənin sualı, müəllimin qeydli cavabı;
- qəbul saatları: Rauf Əliyev çərşənbə 14:00–16:00 (otaq, görüşə 2 nəfər), Leyla Həsənova cümə axşamı 11:00–12:00 (onlayn).

| # | Rol | Edin |
|---|---|---|
| 1 | Tələbə (Aysel) | Menyuda və telefonun alt panelində **Mesajlar** nişanla görünür: sinif söhbətində yeni mesaj var. Siyahıda iki şəxsi söhbət və «Sinif söhbətləri» var. Rauf müəllimlə söhbətdə son mesaj sizindir: «Oxundu» hələ yoxdur. |
| 2 | Tələbə | Sinif söhbətini açın: müəllimin elanları, Murad Babayevin sualı, müəllimin qeydli cavabı. Yazın, `@` ilə üzvü qeyd edin. Mətndə **qalın**, *kursiv*, `kod` və `https://` keçidi işləyir; HTML mətn kimi qalır. |
| 3 | Tələbə | Başqasının mesajında **Şikayət et** → səbəb seçin. Axtarış qutusuna «Kirxhof» yazın: öz yazışmalarınızdan nəticə gəlir. |
| 4 | Müəllim (Rauf Əliyev) | **Mesajlar**-da nişan 1-dir: Ayselin sualını açın, cavab yazın. Tələbədə «Oxundu» görünür (5 saniyəlik sorğu). |
| 5 | Müəllim | Sinif söhbətində tələbənin mesajında **Gizlət**: üzvlər «Müəllim gizlətdi» görür, müəllif öz mətnini görür. Üzvlər siyahısında **Susdur** tələbəni 7 gün susdurur. **Siniflərim** → sinif → «Sinif söhbəti» də bura aparır. |
| 6 | Tələbə | **Qəbul saatları** → Rauf Əliyev → boş vaxt seçib **Qəbula yazıl**. Mövzunu yalnız müəllim görür. |
| 7 | Müəllim | **Qəbul saatları**: yazılış görünür. **Bu günü bağla** (səbəblə): tələbənin görüşü ləğv olunur və o, səbəbi öz ekranında görür. Bildirişdə səbəb və mövzu yoxdur. |
| 8 | Tədris hissəsi (Səadət Hacıyeva) | **Mesaj şikayətləri**: siyahıda mətn yoxdur. Şikayəti açın: **Surəti aç** səbəb istəyir (ən azı 10 simvol). Açılış audit jurnalına düşür. **Qərarı ver**: əsassız, xəbərdarlıq və ya yazma məhdudiyyəti. |
| 9 | Dekanlıq, kafedra müdiri | **Qəbul statistikası**: müəllim üzrə saat, slot və doluluq var. Tələbə adı, mövzu və səbəb yoxdur. |
| 10 | Administrator | **Universitet ayarları** → «Mesajlaşma»: yalnız cəmlər var; mesaj və ad yoxdur. «Mesajlaşma açıqdır» söndürüləndə yazmaq dayanır, oxumaq davam edir. |

Bilinməli: tələbə tələbəyə yazmır və bu qəsdəndir (qərar 3). Moderasiyasız şəxsi kanal açılmamalıdır. Google Classroom-da
tələbələr arası şəxsi yazışma yoxdur. Teams for Education-da məktəblər onu adətən siyasətlə bağlayır. Tələbələr klub və
forumda danışır. Mesajlar şifrələnmədən saxlanır; bunu məxfilik bildirişi və hər
yeni söhbətin altındakı sətir deyir.

## 13. Əlavə demo: AI tutor (≈ 4 dəq.)

Tutor oflayn mühərriklə işləyir: cavabı yalnız fənnin materiallarından qurur və hər fikrə istinad verir. Demo
«Elektrik dövrələrinin nəzəriyyəsi» (ELM-2105) fənnində 30 sintetik tələbənin 8 həftəlik tutor hadisələrini səpir
(`radar_seed.tutor_events`). Müəllimin analitikası buna görə boş deyil. Tələbələrin adları və sualların mətni analitikaya
düşmür.

| # | Rol | Edin |
|---|---|---|
| 1 | Tələbə (Aysel) | **AI tutor** → ELM-2105 → **İzah**: «Om qanunu nədir?». Hər bənddə `[1]` var. Ona basın: sağda (telefonda alt vərəqdə) material, bölmə yolu və vurğulanmış mətn açılır. **Materialda aç** materialı həmin bölməyə sürüşdürür. Cavabın sonunda «Özünüzü yoxlayın» sualı var: cavab yazın və ya «Keç». |
| 2 | Tələbə | **Sokratik**: «Müqaviməti 4 Ω olan rezistora 12 V gərginlik verilib. Cərəyan şiddətini tap.» → 1-ci addım. «Cavabı ver» → 2-ci addım (düstur). «Bilmirəm» → 3-cü addım (materialdakı nümunənin yalnız şərti). Son cavab heç bir addımda görünmür. |
| 3 | Tələbə | İngiliscə və ya rusca soruşun: «What does Ohm's law state?». Cavab sualın dilindədir, sitat materialın dilində qalır. |
| 4 | Tələbə | Açıq tapşırığın mətnini yazın: «Ulduz və üçbucaq birləşmələrində xətt və faza gərginlikləri arasındakı əlaqəni necə çıxarım?». Cavab «Yalnız ipucu» nişanı və tapşırığın adı («Ev tapşırığı: Üçfazalı dövrələr») ilə gəlir: tutor Mühazirə 4-ün «Üçfazalı dövrələr: ulduz və üçbucaq» bölməsinə istinad edərək istiqamət verir, həll vermir. Eyni sualı ingiliscə və ya rusca yazın: yenə «Yalnız ipucu». |
| 5 | Tələbə | Materialda olmayan mövzu: «Tranzistor necə işləyir?». Cavab dürüstdür: «materiallarda tapmadım». **Müəllimə göndər** (anonim seçimi var). Cavabı qiymətləndirin, kopyalayın. **Yeni söhbət** söhbəti silir, günün limitini sıfırlamır. |
| 6 | Müəllim (Rauf Əliyev) | **Fənlərim** → ELM-2105 → **Analitika**: həftəlik suallar, mövzular (tələbə sayı ilə), materiallarda cavabı olmayan termin qrupları (ən azı 5 tələbə), yanlış təsəvvür («Zaman sabiti» sualında B variantı), «yalnız ipucu» verilən tapşırıqlar, imtahan/test vaxtı bloklanan cəhdlər, yönləndirilmiş suallar. Heç bir tələbənin adı yoxdur. 5-dən az tələbəli fəndə yalnız «5-dən az» görünür. |
| 7 | Müəllim | **Tutor rejimləri**: rejimləri, kilidi, qaydaları və «Terminlər» sətirlərini (`termin = sinonim, sinonim`) dəyişin. «Tutoru sına» ilə sınayın: müəllimin söhbəti analitikaya düşmür. |
| 8 | Admin | **AI tutor və model**: provayder yalnız oxunur, açar sahəsi yoxdur. Fənn üzrə gündəlik limiti dəyişin: **Audit jurnalı**nda «AI ayarları dəyişdi» görünür. Bu ayın istifadəsi və büdcə zolağı. |

Bilinməli: tutorun keyfiyyəti `python tools/eval_tutor.py tests/eval/tutor_az.jsonl` ilə ölçülür (94 sual,
`docs/perf/tutor-eval.md`). Real modeli qoşmaq: `docs/runbooks/ai.md`.

## 14. Əlavə demo: «Mənim həftəm» və erkən xəbərdarlıqlar (≈ 4 dəq.)

Səhifə tələbənin öz real sətirlərindən qurulur: dərslər, tapşırıqlar, imtahanlar, qəbul görüşləri, dəstək planı. Demo Ayselə
qəbul edilmiş iki hazırlıq bloku səpir və davamiyyət və bal xəbərdarlıqlarını jurnaldan hesablayır
(`planner.service.seed_demo`). Səpin heç kimə bildiriş, e-poçt və ya push göndərmir.

Üç hekayə başqa tələbələrdədir. Demo rejimində onlara belə daxil olun (giriş kodu qoyulubsa, sonuna `&code=…` əlavə edin):

| Tələbə | Keçid | Hekayə |
|---|---|---|
| `s030` | `/demo/login?user=s030&next=/%23/student/week?tab=warnings` | RİY-1101: həddə iki dərs ehtiyat qalıb, «Diqqət». |
| `s109` | `/demo/login?user=s109&next=/%23/student/week?tab=warnings` | İNG-1105: hədd bir dərs keçilib, «Buraxılmır». |
| `fidan` | `/demo/login?user=fidan&next=/%23/student/week` | Açıq dəstək planının addımı həftənin yanında görünür. |

| # | Rol | Edin |
|---|---|---|
| 1 | Tələbə (Aysel) | **Əsas** → «Bu gün» kartı: dərslər, 48 saat ərzində son vaxtlar, növbəti hazırlıq bloku, xəbərdarlıq. **Mənim həftəm**ə keçin (telefonda alt menyuda «Həftəm»). |
| 2 | Tələbə | **Həftə**: qəbul edilmiş blok və «təklif» nişanlı bloklar bir siyahıdadır, hər təklifin səbəbi yazılıb. Təklifi **Qəbul et**, sonra **Köçür** ilə başqa vaxta keçirin. Dərsin üstünə köçürməyə çalışın: rədd səbəbi formada yazılır. **Lazım deyil** həmin işin təkliflərini söndürür, **Təklifləri qaytar** geri gətirir. «Təkliflər necə qurulur» qaydanı açır. |
| 3 | Tələbə | **Son tarixlər**: bütün fənlərin tapşırıq, imtahan və plan müddətləri bir siyahıda, status sözlə. Bal və rəy burada yoxdur. |
| 4 | Tələbə | **Xəbərdarlıqlar**: vaxtı keçmiş iş. **Necə hesablanıb** qaydanı və mənbəni göstərir, düymə növbəti addıma aparır. **Bu növü susdur** kartı, nişanı və bildirişi söndürür. |
| 5 | Tələbə (`s030`, `s109`) | Davamiyyət kartı: neçə saat planlaşdırılıb, neçəsi buraxılıb, hədd nədir və növbəti addım. Rəqəmlər jurnaldandır. Risk balı heç yerdə görünmür. |
| 6 | Tələbə (Aysel) | **Köməkçi** paneli: «Bu gün nə etməliyəm?». Hər sətirdə `[1]` öz sətrinə aparır. Fənn sualı versəniz, AI tutora yönləndirir. Sual və cavab saxlanılmır. |
| 7 | Tələbə | **Ayarlar**: günlər, boş saatlar, gündəlik hədd, susdurulan növlər, səhər xülasəsi. **Təqvimə ixrac**: lentə son vaxtları, imtahanları və blokları da əlavə etmək olar. |

Bilinməli: xəbərdarlıq heç nə qərarlaşdırmır, imtahana buraxılışı jurnal həll edir. Semestrin ilk həftələrində keçirilən
dərslər az olduğu üçün `s109` hələ həddi keçmir. Köməkçi oflayn qaydalarla cavab verir (`tenant.planner.model` bağlıdır).

---

## 15. Əlavə demo: tədris materialları (≈ 5 dəq.)

Müəllim laboratoriya işini, mühazirə konspektini və metodik vəsaiti dərc olunmuş sillabusun həftələri üzrə hazırlayır.
Qaralama yalnız fənnin öz materiallarından dolur və hər hissə mənbəsini göstərir. Material olmayan yerdə «müəllim
yazmalıdır» qalır. Kafedra müdiri təsdiqləyir, müəllim dərc edir, tələbə oxuyur.

Demo «Fizika I: Mexanika» (FİZ-1103) fənnində dərc olunmuş sillabus və üç sənəd səpir (`content/teaching-docs.json`): dərc olunmuş
laboratoriya işi № 1, yarımçıq konspekt və təsdiq gözləyən laboratoriya işi № 2. Fənnin müəllimi Səbinə Kazımovadır:
`/demo/login?role=teacher&user=sebine&next=/%23/teacher/docs` (giriş kodu varsa, `&code=...` əlavə edin).

| # | Rol | Edin |
|---|---|---|
| 1 | Müəllim (Səbinə Kazımova) | **Tədris materialları** → «Fizika I»: üç sənəd üç vəziyyətdədir. Konspekti açın: işarəli hissələr təsdiq gözləyir, boş yerlər müəllimin mətnini istəyir, sağdakı siyahı təqdimetməyə nəyin mane olduğunu deyir. |
| 2 | Müəllim | **Yeni sənəd** → laboratoriya işi → həftə. «Materialdan qaralama»: mətn fənnin materialındandır, hər abzasın mənbəsi var. Boş yerə öz mətninizi yazın, işarəli hissələri təsdiqləyin. «Blok əlavə et» ilə düstur (LaTeX) və şəkil əlavə edin: şəklin alt mətni və hüququ məcburidir. |
| 3 | Müəllim | **Təsdiqə göndər**. Göndərilən versiya dəyişmir. Siyahıda «Təsdiq gözləyir» görünür. |
| 4 | Kafedra müdiri (Vüsal Məmmədzadə) | **Materialların təsdiqi**: növbədə «Laboratoriya işi № 2» gözləyir. Açın, bölməyə qeyd yazın, **Geri qaytar** səbəb istəyir. Müdir mətni dəyişmir. |
| 5 | Müəllim | Qeydi həll edin, düzəldin, yenidən göndərin. Müdir **Əvvəlki göndərişlə müqayisə et** ilə fərqi görür və protokolun nömrəsi, tarixi ilə təsdiqləyir. |
| 6 | Müəllim | **Sənədi dərc et**. Sənəd fənnin materialı olur: AI tutor ona istinad edir. «Tapşırığa bağla» rubrikanı tapşırığa köçürür, «Test studiyasına sual göndər» sualları qaralama kimi göndərir. |
| 7 | Tələbə (Aysel) | «Fizika I» → materiallar → laboratoriya işi № 1: titul, mündəricat, düsturlar, istinadlar və kafedranın protokolu. **Çap et** brauzerdən PDF verir. Qaralama və təsdiq gözləyən sənəd görünmür. |

Bilinməli: susmaya görə oflayn mühərrik işləyir, «AI ilə yaz» düyməsi yalnız model qoşulanda görünür
(`docs/runbooks/ai.md`). Model bir dəfəyə bir bölmə yazır və təhlükəsizlik qaydalarını heç vaxt yazmır. Demoda çapda
«DEMO» damğası var. Dərc olunmuş versiya dəyişmir: düzəliş yeni versiyadır.

---

## English quick start

1. Run one of: `docker compose -f infra/compose.demo.yml up --build` · `./demo.sh` (macOS/Linux) · `demo.bat` (Windows) · `python backend/run.py --reset --port 5070`.
2. Open http://localhost:5070/?lang=en&demo=1 to present in English (`?lang=ru&demo=1` for Russian). The scripts open the Azerbaijani version, http://localhost:5070/?demo=1.
3. Follow the presenter panel (bottom-left). **Next** switches role, opens the right screen and highlights what to show; the panel tells you what to say.
4. The 8 steps take about 2:45: leadership sees risk → teacher sees who and why → one-click support plan grounded in the
   teacher's lectures → the student sees support (never a score) → tutor activity ticks plan steps automatically → leadership sees measured impact.
5. To run it again, restart (all launchers reset the demo data) or run `python backend/run.py --reset`.

Requirements: Python 3.10+ (standard library only) or Docker. No internet connection or API keys are needed.
