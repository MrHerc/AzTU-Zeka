# Tələbə köməkçisi (Task 54): yekun plan

Tarix: 2026-12-22. Mənbələr: `docs/plans/student/decisions.md` (D1–D22, §3–§8), kod (hər iddia aşağıda fayl:sətirlə, baza
`386cdf0`), `docs/plans/messaging/final-plan.md` (eyni forma), `docs/handover.md` (tam test dəsti hər paketdə bir dəfə).
Ölçülər təzə səpilmiş demo bazada götürülüb (`store.init()`, 2026-12-22).

Bu sənəd `decisions.md`-ni əvəz etmir. §1-dəki düzəlişlər istisnadır: ziddiyyətdə bu sənəd əsasdır.

## 0. Girişlərin kodla yoxlanması

| İddia | Kodda | Nəticə |
|---|---|---|
| Həftəlik dərslər `timetable.service.week_of` | `timetable/service.py:212`; `repo.py:641` fənnin **bütün** aktiv sətirlərini verir | qismən: yarımqrupu ayırmır (§1.1) |
| Tələbənin öz dərsləri | `timetable/service.py:150` `lessons_of`, `repo.py:187` `student_lessons` (qrup, yarımqrup, qeydiyyat tarixi); kampus köməkçisi artıq bunu oxuyur (`assistant/service.py:120`) | doğrudur, 1 sorğu |
| İşlər, son vaxtlar, testlər, imtahan tarixləri bir yerdən | `classwork/service.py:1358` `my_work`: 4 sorğu; `domain.py:124` `student_state`, `:132` `student_view` | doğrudur |
| Xatırlatma pillələri | `classwork/domain.py:407` `TIERS` (48 s, 24 s, 2 s, vaxtında), `service.py:1231` `remind` | doğrudur; planner son vaxt bildirişi göndərmir |
| Davamiyyət həddi və imtahana buraxılış | `journal/service.py:320` `course_standing`, `domain.py:54` `standing`, `:19` `WARNING_SHARE=0.8`; imtahan siyahısı `exam/service.py:172` | doğrudur; bir tələbə üçün 11 sorğu, fənnin 120 tələbəsi üçün də 11 sorğu (26 ms) |
| Dərc olunmuş ballar | `journal/service.py:902` `student_grades` (20 sorğu), `:838` `published_results` (sabit sorğu, istənilən sayda tələbə), `:435` `course_grading` (`pass_mark` 51) | doğrudur |
| Radar planları | `legacy/r_radar.py:201`; `iv_out` → `refresh` (`:39`) GET-də yazır; addım növləri `read, practice, attend, consult, tutor, quiz` (`radar.py:525–553`) | D1 doğrudur; D8 yalnız ikisini sayır (§1.9) |
| Radar sorğuda hesablanmır | `radar.summary` işi (`periodic.py:176`, `:248`), `radar.py:457` | doğrudur; planner `radar.analysis` çağırmır |
| Qəbul saatları | `qa/office_hours.py:220` `mine`, `:226` `calendar_events`, `:83` `hours_of`; keçid `/office-hours?teacher=` (`office-hours.js:92`) | doğrudur |
| Mesaj keçidi | `/messages?to=` (`inbox.js:64`) | doğrudur |
| İmtahanlar | `exam/service.py:131` `dates_for` (`open, closed, released`), `:59` `taking`, `:39` `open_count` | doğrudur |
| iCal lenti | `timetable/routes.py:132–164`, `service.py:356–388`, `ical_feeds` (`0190:28`), limitlər `security.py:184` | doğrudur; lent yalnız dərs və qəbul görüşü daşıyır |
| Bildiriş kanalları | `store.py:188` `notify`, `comms/domain.py:22–41`, push başlığı `comms/service.py:469` | doğrudur; `risk` və `digest` növü yoxdur |
| AI qatı | `ai/service.py:90` `reserve`, `:140` `gate`, `:171` `sender`, `:259` `injection`; razılıq `identity/privacy.py:82` | qismən: gündəlik limit yalnız `tutor` və `campus` kanalını sayır (`ai/repo.py:45`) (§1.4) |
| Əsas səhifə | `r_learning.py:343`, `student.js:30–106` | **natamam oxunub**: «Bu gün» kartından başqa «Bu həftənin son tarixləri» (`work.js:264`), üzrsüz qayıb sətri (`student.js:46`) və plan kartı (`radar.js:306`) var (§1.5) |
| «Demo üçün mövcud sətirlər kifayətdir» (qərarlar §7) | demo tələbə `aysel`: imtahan 0, qəbul görüşü 0, plan 0, altı fəndə status `normal` (22 saatdan 2) | **yanlışdır** (§1.7) |
| INVENTORY, saxlama | `identity/repo.py:366`, `privacy.py:45`, `periodic.py:61` | doğrudur |

## 1. Planın yoxlanması: düzəlişlər və tapılan çatışmazlıqlar

1. **Həftə tələbənin öz dərslərindən qurulur, `week_of`-dan yox.** `week_of` fənnin hər sətrini verir: 2-ci yarımqrupun
   laboratoriyası 1-ci yarımqrupun tələbəsində «məşğul vaxt» olardı. Qərar: yeni ötürücü
   `timetable.service.my_week(c, user, monday)`: `student_lessons` (ləğv olunmuşlar çıxılır; `course_id`, `timetable_id`
   sütunları əlavə olunur) üstəgəl vahidi olmayan köhnə sətirlər (bir `IN` sorğusu). Cəmi 2 sorğu (`week_of`: 13).
   `/api/schedule`-in tələbə qolu da `my_week` oxuyur ki, iki səhifə eyni cavab versin (TT-02).
2. **`work` xəbərdarlığı saxlanmır, oxuyanda hesablanır.** Səhifə `my_work`-u onsuz da oxuyur (bir sorğu). Tələbə işi
   təhvil verən kimi kart itir, 30 dəqiqə köhnə qalmır. `planner_warnings` yalnız `attendance` və `score` saxlayır;
   açarı `(student_id, course_id, kind)` olur (`ref` sütunu düşür).
3. **İş hər fənni hər dəfə gəzmir.** Universitet ölçüsündə tam dövrə job runner-i dəqiqələrlə tutar (tək runner:
   `push.send`, `timetable.work` gözləyər). Qərar: `planner.warnings` 10 dəqiqədə bir yalnız **dəyişən** fənləri
   hesablayır: `grade_events.seq` göstəricisi (`0490:27`, hər davamiyyət və bal yazısı bu zəncirdədir), bir gedişdə ən
   çox 200 fənn. `planner.sweep` gündə bir dəfə (04:30) açıq semestrin bütün fənlərini 100-lük hissələrlə gəzir
   (cədvəl dəyişməsi, köhnəlmiş sətir); açıq imtahan olanda gözləyir. Hər fənn öz qısa tranzaksiyasıdır.
4. **Çat gündəlik limitə düşmür.** `ai/repo.py:45` yalnız `('tutor','campus')` sayır. Qərar: `planner` kanalı həmin
   siyahıya və statistikaya (`:87`) əlavə olunur (AI-01). Əks halda D-nin «ümumi gündəlik limit» iddiası yalan olur.
5. **Əsas səhifədə təkrar.** «Bu gün» kartı `#today-card` **və** `#work-week` kartını əvəz edir (son vaxtlar eyni kartda,
   tam siyahı «Mənim həftəm»də). Kartda davamiyyət xəbərdarlığı varsa, mərcan rəngli «N üzrsüz qayıb» sətri çəkilmir.
   Radarın plan kartı (`#plan-slot`) qalır. `student_home` cavabından `today` və onun 13 sorğusu çıxır.
6. **Bildiriş növləri və kimə görünür.** Yeni `risk` «Erkən xəbərdarlıqlar» və `digest` «Səhər xülasəsi». İkisi də
   `EMAIL_OFF`-da, heç biri `PUSH_TITLE` və `PUSH_BODY`-də deyil: push yalnız növün adını deyir. Ayarlar ekranı bütün
   növləri hamıya göstərir (`comms/service.py:202`); qərar: `STUDENT_KINDS = {"risk","digest"}` başqa rollara
   göstərilmir. Xülasənin tək açarı `planner_prefs.digest`-dir (iki yerdə iki açar olmur).
7. **Demo.** `aysel`-də yalnız bir gecikmiş iş var. Verilən var: `fidan` (açıq plan), `s030` (RİY-1101: 15 saatdan
   14, status `warning`), `s109` (İNG-1105: `not_admitted`). Qərar: `planner.service.seed_demo` `aysel`-ə iki qəbul
   edilmiş blok yazır və xəbərdarlıq hesabını bir dəfə işlədir; `docs/DEMO.md` §13 üç tələbə ilə gəzir. Demo imtahan
   səpilmir (açıq imtahan tutoru bağlayır, `integrity.check`-i 30 dəqiqəyə keçirir).
8. **«Blokdan imtina» element səviyyəsindədir.** D-də imtina edilən hər blok tələbi 1 saat azaldır; ən erkən boş yer
   yenə eyni yer olur və təkrar imtina eyni sətrə düşür (idempotentlik tələbi ilə ziddiyyət). Qərar: təklifdə «Lazım
   deyil» həmin elementin **qalan** təkliflərini söndürür (`planner_skips`, PK `(student_id, kind, ref)`), «Təklifləri
   qaytar» geri açır. Qəbul edilmiş blok ayrıca silinir. `planner_blocks` yalnız qəbul edilmiş blok saxlayır.
9. **Plan addımları.** Blok alır: `read`, `practice`, `quiz` (1 saat). Yalnız siyahıda görünür: `attend`, `consult`,
   `tutor`. İstinad `plan:{plan_id}:{indeks}` (addımın id-si yoxdur; indeks sabitdir, `r_radar.py:223`). Oxu yeni
   `radar.open_plans(c, sid)` ilə: `idx_iv_student`, `refresh` çağırılmır. Avtomatik işarələr tələbə plan səhifəsini
   açanadək köhnə qala bilər; həftə səhifəsi bunu yazır («plan səhifəsində yenilənir»).
10. **Status adları classwork-un adlarıdır** («İşlərim», `frontend/js/work.js` `STATE`). Yeni lüğət yaranmır: `assigned`
    «Gözləyir», `revision` «Yenidən işləməyə qaytarılıb», `missing` «Çatışmır» (`late_rule`-a görə «hələ qəbul olunur» və ya
    «qəbul olunmur»), `submitted` «Göndərilib» (`late=1`: «Gec göndərilib»), `returned` «Qaytarılıb». Planner cavabı açıq açar siyahısı ilə
    qurulur: `score`, `feedback`, `rubric_marks`, `score_reason`, `graded_by` heç vaxt köçürülmür.
11. **Təcililik classwork pillələri ilə.** Son vaxt sətrində nişan: «48 saatdan az», «24 saatdan az», «2 saatdan az».
    Hədlər `classwork.service.reminder_tiers()` ötürücüsündən gəlir, planner-də təkrar yazılmır.
12. **Davamiyyət qaydası dəqiq yazılır** (jurnalın sahələrindən, yeni jurnal kodu olmadan). `h = ceil(planned_hours /
    planned_lessons)`; `left = (allowed_hours − missed_hours) // h`. Səviyyə: `out` (status `not_admitted`); `critical`
    (`left = 0`: növbəti qayıb həddi keçir); `watch` (`left ≤ 2` və ya status `warning`). `incomplete` statusunda
    xəbərdarlıq yoxdur. Mətn: «Daha {left+1} üzrsüz qayıb olsa, imtahana buraxılmayacaqsınız.»
13. **Bal qaydası dəqiq yazılır.** S1: dərc olunmuş komponent (davamiyyət və imtahan xaric) `pass_mark` faizindən
    aşağıdır. S2: fənn üzrə son qaytarılmış işin faizi əvvəlki ən azı 2 qaytarılmış işin ortasından 20 bənd aşağıdır.
    S3 (P2): dərc olunmamış bütün komponentlər tam bal alsa belə `pass_mark − semestr balı > imtahanın maksimumu`
    olduqda səviyyə `critical`; lazım olan imtahan balı maksimumun 80%-dən çoxdursa, rəqəm sətirdə yazılır. Fənn üzrə
    bir `score` kartı (ən çox 3 komponent). Heç biri bildiriş göndərmir (D6).
14. **«Bir növbəti addım» sabit pilləkəndir** (`planner/domain.next_step`, I/O yoxdur). İmkanları servis verir: müəllim,
    onun qəbul saatı, mesajlaşma açıqdır, açıq plan, AI razılığı və açıq imtahanın olmaması, `late_rule`, müraciət növü
    açıqdır.
    - `attendance` watch/critical: müəllimə yaz → (mesajlaşma bağlıdırsa) qəbul saatı → davamiyyət səhifəsi.
    - `attendance` out: «Qayıbı üzrlü et» (`absence_excuse` açıqdırsa) → davamiyyət səhifəsi.
    - `work`: `late_rule=mark` işi aç; `refuse` müəllimə yaz → işi aç.
    - `score`: açıq Radar planı → qəbul saatı → tutor (`?mode=socratic`; razılıq var, fənnin açıq imtahanı yoxdur) →
      müəllimə yaz → fənn səhifəsi.
15. **Bildirişin mətni.** Portaldakı başlıq «Davamiyyət xəbərdarlığı: {fənn}», mətn «Ətraflı: Mənim həftəm». Qayıb sayı
    və hədd yalnız səhifədədir (tələbə e-poçtu açsa belə rəqəm getmir). Şərt aradan qalxanda sətir silinmir, `level='ok'`
    olur: eyni səviyyə semestr ərzində ikinci dəfə bildirilmir, yalnız ağırlaşma bildirilir. `ok` sətirlərini `sweep`
    30 gündən sonra silir.
16. **Çatda razılıq.** Oflayn qaydalar razılıq istəmir (tələbənin öz sətirləridir, AI deyil). Model yalnız üç şərt
    birlikdə olanda çağırılır: `cfg.local`, `ai.gate` icazəsi, `privacy.allowed(c, uid, "ai")`. Xarici model heç vaxt
    (D16). Marşrut `slow=True`-dur.
17. **Saxlama müddəti sabitdir.** `RETENTION` lüğətinə yeni açar hər PUT-u və admin ekranını dəyişir. Qərar:
    `planner.domain.BLOCK_DAYS = 180` sabiti, `retention.purge` çağırır, `data-inventory.md`-də yazılır.
18. **Ortaq fayllar.** `content` proqramı ilə ortaq: `shell.js`, `main.js`, `index.html`, `legacy/routes.py`,
    `periodic.py`, `matrix.json`, `test_a11y.py`, `tools/queryplan.py`, yaradılan kataloqlar (`frontend/locales`,
    `core/locales`). Dəyişikliklər yalnız əlavədir. Kataloq toqquşması birləşmədə `tools/i18n.py build` ilə həll olunur.
19. **Birdəfəlik `.ics` yüklənməsi qurulmur.** Tələb «məxfi, ləğv olunan lent»dir; mövcud lent bunu ödəyir (§7).

## 2. Hədəf axın, ekran-ekran

**2.1 Əsas səhifə `/student`: «Bu gün» kartı.** Sıra: bugünkü dərslər (vaxt, fənn, otaq, «indi» nişanı), 48 saat
içindəki son vaxtlar (status və təcililik nişanı), bugünkü qəbul görüşü, növbəti hazırlıq bloku, ən ağır 3
xəbərdarlıq (hər biri bir düymə ilə). Altında «Mənim həftəm» keçidi. Boş gün: «Bu gün dərs və son vaxt yoxdur».

**2.2 «Mənim həftəm» `/student/week`** (`?offset=` −1..+4, `?tab=`). Başlıq: həftə, «əvvəlki / bu həftə / növbəti»,
«Ayarlar», «Təqvimə ixrac».
- **Tab «Həftə».** Yeddi gün, hər gün vaxt sırası ilə siyahı (1280 px-də 7 sütun, 390 px-də alt-alta; mütləq
  mövqeli təqvim yoxdur). Sətir növləri: dərs, son vaxt, imtahan pəncərəsi, qəbul görüşü, plan addımı, qəbul edilmiş
  blok, təklif (kəsik xətli, «təklif» sözü ilə). Təklifdə: səbəb («Son vaxt cümə 23:59; 10 ballıq iş ≈ 2 saat; 1-ci
  saat»), «Qəbul et», «Başqa vaxt», «Lazım deyil». Blokda: «Köçür», «Sil»; iş təhvil verilibsə «tamam»; dərs və ya
  görüşlə kəsişirsə «toqquşur». Altda: «N saat sığmadı» (elementlərlə), «Müddətsiz» (həll edilməmiş qiymətli testlər),
  «Təkliflər necə qurulur» (qaydanın mətni: D8–D11).
- **«Başqa vaxt» / «Köçür».** Modal: gün (bu gündən 14 gün), saat (30 dəqiqəlik addım, ayarlardakı aralıqda).
  Sürükləmə yoxdur (WCAG 2.5.7). Rədd səbəbi formanın içində `role="alert"` ilə.
- **Tab «Son tarixlər».** Bütün fənlər üzrə bir xronoloji siyahı: açıq işlər, son 14 günün bağlanmış işləri, imtahan
  pəncərələri, plan müddətləri. Sütunlar: nə vaxt, fənn, ad, status (mətnlə), təcililik. Sətir işin öz səhifəsinə aparır.
  Bal və rəy yoxdur. Süzgəc: fənn, «yalnız açıq».
- **Tab «Xəbərdarlıqlar».** Kart: başlıq (növ və fənn), izah (qayda və rəqəmlər), «necə hesablanıb» (açılan sətir:
  planlaşdırılmış saat, buraxılan saat, hədd, mənbə «jurnal, yoxlanıb: vaxt»), bir düymə (növbəti addım), «Bu növü
  susdur». Susdurulmuş növ: «N növ susdurulub: … · Aç». Bal, ehtimal, rəng şkalası yoxdur; səviyyə sözlədir: «Diqqət»,
  «Kritik», «Buraxılmır».
- **«Köməkçi» paneli** (səhifənin altında, 390 px-də tam en). Hazır suallar: «Bu gün nə etməliyəm?», «Bu həftə nə
  var?», «Nəyi gecikdirmişəm?». Cavab bəndlərdir, hər bənd `[n]` ilə öz sətrinə keçid verir; altında mühərrikin adı.
  Başqa sualda: nə soruşmaq olar və «AI tutor», «Kampus köməkçisi» keçidləri. Tarixçə saxlanmır, səhifə yenilənəndə
  boşalır.
- **«Ayarlar» modalı.** Hazırlıq günləri (B.e.–Bazar seçimləri), aralıq (09:00–21:00), gündə ən çox blok (0–6; 0:
  təklif yoxdur), susdurulan növlər, «Səhər xülasəsi» (bağlı), izah: «08:00-dan sonra, gündə bir dəfə, yalnız saylar».
- **«Təqvimə ixrac» modalı.** Mövcud lent (`/api/me/calendar`: yarat, yenilə, söndür) üstəgəl seçim: «Son vaxtları,
  imtahan pəncərələrini və hazırlıq bloklarını da göndər» (bağlı). İzah: lenti oxuyan təqvim xidməti bu məlumatı görür;
  bal və xəbərdarlıq lentdə heç vaxt yoxdur.

**2.3 Menyu.** NAV «Əsas» qrupu: «Mənim həftəm» (`/student/week`, nişan: susdurulmamış davamiyyət və bal
xəbərdarlıqlarının sayı). BOTTOM: «Cədvəl» yerinə «Həftəm»; həftə səhifəsində «Dərs cədvəli» keçidi qalır.

**2.4 Bildirişlər.** Davamiyyət xəbərdarlığı yarananda və ya ağırlaşanda (`risk`); səhər xülasəsi (`digest`,
yalnız açan tələbəyə, «Bu gün: 3 dərs, 2 son vaxt» / «1 hazırlıq bloku · 1 xəbərdarlıq»). Başqa bildiriş əlavə olunmur.

**2.5 Müəllim, dekanlıq, rəhbərlik, admin.** Heç bir yeni ekran və marşrut yoxdur.

## 3. Model (miqrasiya `0540_planner.sql`)

- `planner_blocks(id PK, student_id, kind 'work'|'exam'|'step', ref TEXT, day, start, end, created_at, updated_at)`.
  İndeks `(student_id, day)`; unikal `(student_id, day, start)`; `(day)` (təmizləmə).
- `planner_skips(student_id, kind, ref, created_at, PRIMARY KEY(student_id, kind, ref))`.
- `planner_warnings(student_id, course_id, kind 'attendance'|'score', level 'ok'|'watch'|'critical'|'out', facts TEXT
  JSON, first_at, updated_at, notified_level, PRIMARY KEY(student_id, course_id, kind))`. İndeks `(course_id)` (işin
  müqayisəsi). Mətn saxlanmır.
- `planner_prefs(student_id PK, digest INT 0|1, digest_day TEXT, data TEXT JSON {mute, from, to, days, daily_max,
  feed_extra}, updated_at)`. Qismən indeks `(digest_day) WHERE digest=1`.
- Ayarlar: `planner_seq` (zəncir göstəricisi), `planner_sweep` (gündəlik dövrənin göstəricisi).

Dörd cədvəlin `student_id` sütunu `INVENTORY`-də (export, sil) və `docs/privacy/data-inventory.md`-dədir.

Marşrutlar (hamısı `roles=("student",)`, `student_id` yalnız sessiyadan):

| Marşrut | Qeyd |
|---|---|
| `GET /api/planner/week?offset=` | dərs, son vaxt, imtahan, görüş, addım, blok, təklif, sığmayan, müddətsiz |
| `GET /api/planner/today` | `week`-in proyeksiyası: əsas səhifə kartı |
| `GET /api/planner/deadlines?course=&open=` | vahid siyahı |
| `GET /api/planner/warnings` | kartlar, susdurulanlar, «yoxlanıb» |
| `GET`, `PUT /api/planner/prefs` | ayarlar, susdurma, xülasə, `feed_extra` |
| `POST /api/planner/blocks`, `PUT`, `DELETE /api/planner/blocks/{id}` | qəbul, köçürmə, silmə |
| `PUT`, `DELETE /api/planner/skips` (`{kind, ref}`) | «Lazım deyil», «Təklifləri qaytar» |
| `POST /api/planner/ask` (`slow=True`) | köməkçi |

## 4. Qurma tapşırıqları

Prioritet: P1 (olmadan qəbul yoxdur), P2 (bu proqramda qurulur, P1-dən sonra). Hər tapşırığın meyarı test və ya brauzer
yoxlamasıdır.

### Paket B1: nüvə (model, həftə, təklif, blok, siyahı)

| № | P | Tapşırıq və fayllar | Qəbul meyarı |
|---|---|---|---|
| PL-01 | P1 | `0540_planner.sql`; `modules/planner/{__init__,domain,repo,service,routes}.py`; `legacy/routes.py` importu; `INVENTORY` (4 sütun) və `data-inventory.md` | `manage.py migrate` təmiz; `test_layers.py` (domain I/O-suz, SQL yalnız `repo.py`); `test_privacy.py` yaşıl |
| TT-01 | P1 | `timetable.service.my_week` (+ `repo.student_lessons`-ə `course_id`, `timetable_id`; `repo.unitless_rows`) | 1-ci yarımqrupun tələbəsi 2-ci yarımqrupun laboratoriyasını almır; ləğv olunmuş dərs yoxdur; 2 sorğu |
| TT-02 | P1 | `/api/schedule` tələbə qolu `my_week` oxuyur (`r_learning.py:253`) | eyni tələbə üçün cədvəl və həftə səhifəsi eyni dərsləri verir; müəllim qolu dəyişmir |
| PL-02 | P1 | Ötürücülər: `classwork.service.reminder_tiers`, `radar.open_plans`, fənn kreditləri (mövcud `my_courses` və ya bir sətirlik ötürücü) | `open_plans` heç nə yazmır (`total_changes` dəyişmir); planner heç bir `repo.py` import etmir |
| PL-03 | P1 | `domain.effort` (D8, D9), `domain.suggest` (§5.2 qərarlar, §1.8) | vahid testlər: eyni giriş eyni çıxış (100 təsadüfi giriş, sabit toxum); heç bir təklif dərs ±15 dəq, görüş, blokla kəsişmir; hamısı ayar aralığında və son vaxtdan əvvəl; gündə ≤ `daily_max`; element üçün gündə 1 (son 2 gündə 2); cəm ≤ tələb; sığmayan saat = tələb − yerləşən; gecikmiş `mark` işi ən yaxın boş yerə |
| PL-04 | P1 | `service.week`, `today`, `deadlines`; marşrutlar | cavabda `score`, `feedback`, `rubric_marks` açarı heç bir dərinlikdə yoxdur (qaytarılmış ballı işlə); `draft` imtahan yoxdur, gələcək pəncərəli `open` imtahan var; qaralama tapşırıq yoxdur; status adları §1.10; sorğu sayı demo bazada və 3 qat tələbə ilə eynidir (≤ 20) |
| PL-05 | P1 | Bloklar: `POST`, `PUT`, `DELETE`; `repo.lock`; `LIMITS["planner_write"]` | rədd olunur (400/409, tərcüməli): keçmiş vaxt, son vaxtdan sonra (gecikmiş iş istisna), dərs və ya görüşlə kəsişmə, 60 dəqiqədən fərqli, 14 gündən uzaq, gündə 13-cü blok, yad və ya bağlı element; eyni sorğunun təkrarı yeni sətir yaratmır; iki paralel sorğudan biri keçir; yad `id` olmayan `id` ilə bayt-bayt eyni 404 |
| PL-06 | P1 | `planner_skips`: `PUT`, `DELETE` | «Lazım deyil»dən sonra elementin təklifi yoxdur, qəbul edilmiş bloku qalır; təkrar `PUT` eyni vəziyyət; «qaytar»dan sonra təklif geri gəlir |
| PL-07 | P1 | Ayarlar: `GET`, `PUT /api/planner/prefs`, `domain.prefs_input` | yanlış gövdə 400 (naməlum açar, `from ≥ to`, 2 saatdan dar aralıq, boş günlər, `daily_max` 7, naməlum susdurma növü); defolt D11 |
| PL-08 | P1 | `matrix.json` (bütün marşrutlar yalnız `student`), `TRACED_WRITES`-a `/api/planner/` | `test_authz_matrix.py` yaşıl; müəllim, dekanlıq, kafedra müdiri, akademik ofis, rəhbərlik, admin hər marşrutda 403; yad bloka yazı `traced()` ilə izdədir |
| PL-09 | P1 | «GET yazmır» testi | hər planner GET-dən sonra `total_changes` əvvəlki dəyərdədir (başlanğıc dəyərlə müqayisə) |

### Paket B2: xəbərdarlıq, bildiriş, xülasə, lent

| № | P | Tapşırıq və fayllar | Qəbul meyarı |
|---|---|---|---|
| W-01 | P1 | `planner/warnings.py`; `domain.attendance_level`, `domain.score_facts` (§1.12, §1.13) | sərhəd testləri: planlı 90, hədd 25%, `h=2`: buraxılan 16 → yox; 18 → `watch` («3 qayıb»); 22 → `critical` («növbəti qayıb»); 23 → `out`; `incomplete` → yox; S1 50% → var, 51% → yox; S2 iki işlə yox, üçüncü iş 20 bənd aşağı → var, 19 bənd → yox |
| W-02 | P1 | Ötürücülər: `journal.service.changed_courses(c, seq, limit)`, `classwork.service.returned_scores(c, course_id)` | `changed_courses` indekslə oxuyur (plan testində skan yoxdur); yalnız qaytarılmış işin faizi gəlir |
| W-03 | P1 | İşlər `planner.warnings` (10 dəq, artımlı) və `planner.sweep` (04:30, hissə-hissə); `periodic.py` importu | davamiyyət yazısından sonrakı gedişdə həmin fənnin sətri yaranır, başqa fənn oxunmur; dəyişməyən sətir yazılmır (`updated_at` eyni); üzrlü hesab ediləndə `level='ok'`; açıq imtahanda `sweep` gözləyir; iş akademik cədvələ yazmır (iz: yalnız `planner_*`, `notifications`, `settings`) |
| W-04 | P1 | Oxu: `service.warnings` (saxlanan + canlı `work`), `domain.next_step` (§1.14), susdurma | pilləkənin hər qolu cədvəl testi ilə; mesajlaşma bağlı → qəbul saatı; razılıq yox və ya açıq imtahan → tutor keçidi yoxdur; `work` kartı təhvildən dərhal sonra yoxdur; susdurulmuş növ nə kartda, nə nişanda, nə bildirişdə; «1 növ susdurulub» sətri var; cavabda risk balı, ehtimal, `drivers` yoxdur |
| W-05 | P2 | S3: «keçid üçün imtahandan N bal lazımdır» | vahid test: semestr 12/50, qalan komponent yox, imtahan 50 → sətir «39»; çatmırsa `critical`; dərc olunmamış bal hesabda yoxdur |
| N-01 | P1 | `comms.domain`: `risk`, `digest`, `STUDENT_KINDS`; `comms.service.prefs` süzgəci | müəllimin ayarlar siyahısında bu iki növ yoxdur; tələbədə var, e-poçt bağlı |
| N-02 | P1 | Davamiyyət bildirişi (§1.15), `notified_level` | yeni `watch` → 1 bildiriş; eyni səviyyə ikinci gedişdə → 0; `critical`-ə keçid → 1; `ok` və yenə `watch` → 0; push yükündə başlıq növün adıdır, mətn boşdur, fənn və rəqəm yoxdur; `work` və `score` bildiriş yaratmır |
| N-03 | P1 | `planner.digest` işi (15 dəq, 08:00–12:00, 200 tələbə/gediş) | xülasəni açmayan tələbəyə getmir; gündə bir (`digest_day`); boş gündə getmir, gün işarələnir; mətn yalnız saylardır; imtahan verən tələbəyə getmir; sakit saat 09:00-da bitirsə push ondan əvvəl çatdırılmır (comms testi kimi) |
| F-01 | P1 | Lent: `planner.service.calendar_events`; `timetable.service.feed_events` tələbə qolu | `feed_extra=0`: lent əvvəlki kimi bayt-bayt; `=1`: son vaxt (30 dəq), imtahan açılır/bağlanır, bloklar ayrı `UID` ilə; lentdə bal, rəy, xəbərdarlıq sözü yoxdur; söndürülmüş tokenə 404; müəllimin lentinə heç nə əlavə olunmur |
| B-01 | P2 | `/api/badges`-ə `week` (susdurulmamış `watch`+ sətirlər) | bir indeksli sorğu; susdurandan sonra 0 |

### Paket B3: köməkçi çatı

| № | P | Tapşırıq və fayllar | Qəbul meyarı |
|---|---|---|---|
| AI-01 | P1 | `ai/repo.py:45`, `:87`: `planner` kanalı | planner sualı gündəlik limitə düşür: limitdə 429; admin AI ekranındakı say artır |
| A-01 | P1 | `planner/chat.py`: niyyətlər (az/en/ru: bu gün, sabah, həftə, son vaxtlar, gecikənlər, xəbərdarlıqlar), `[n]` istinadları, `LIMITS["planner_ask"]` (`MEMORY_ONLY`) | `tests/eval/planner_az.jsonl` (30 sual, üç dil): ən azı 28 düzgün niyyət; cavabın hər bəndində mövcud sətrə `[n]`; naməlum sualda keçidlər; sual 2000 simvoldan uzun → 400 |
| A-02 | P1 | Qadağalar | imtahan verən tələbəyə 403 (tutor kimi); cavabda və modelə gedən mətndə bal, rəy, faiz, xəbərdarlıq rəqəmi, imtahan sualı, iş mətni yoxdur (ballı və rəyli işlə, `provider.chat` tutulur); tarixçə cədvəli yoxdur; sual audit və jurnalda yoxdur |
| A-03 | P1 | Model yolu (§1.16): `ai.reserve`, `ai.gate`, `ai.sender`, `ai.injection`; başlıqlar etibarsız məlumat blokunda | xarici model açıq və razılıq olsa belə çağırılmır; yerli model: `ai` razılığı yoxdursa oflayn; inyeksiya mətnində oflayn; çıxışda `[n]` yoxdur və ya mövcud olmayan sətrə gedirsə oflayn cavab; provayder xətasında oflayn; ad və qrup maskalanır |
| A-04 | P1 | `tests/security/test_planner_security.py` | yuxarıdakılar və PL-08 bir faylda; `test_layers.py`: planner yalnız `ai.service` çağırır, `engine.llm_chat` yox |

### Paket B4: ekranlar

| № | P | Tapşırıq və fayllar | Qəbul meyarı |
|---|---|---|---|
| U-01 | P1 | `frontend/js/week.js`, `frontend/css/m-week.css`, `index.html`, `main.js` importu: üç tab, modallar | brauzer: qəbul et → blok görünür, köçür, sil, «lazım deyil», «qaytar»; rədd səbəbi formada; 390 px-də üfüqi sürüşmə 0 |
| U-02 | P1 | Əsas səhifə kartı (`student.js`; `work.js`-dən `weekDeadlinesCard` çağırışı çıxır; `student_home`-dan `today`) | eyni dərs və eyni son vaxt səhifədə bir dəfə; davamiyyət xəbərdarlığı varsa mərcan sətir yoxdur; tur (`data-tour`) işləyir |
| U-03 | P1 | `shell.js`: NAV, BOTTOM, nişan | 390 px-də alt menyuda «Həftəm»; aktiv bənd `/student/week`-də işıqlanır |
| U-04 | P1 | Köməkçi paneli | hazır suala cavab, `[n]` keçidi öz sətrinə aparır; `aria-live="polite"`; limit və imtahan rəddi mətnlə |
| U-05 | P1 | Ayarlar və «Təqvimə ixrac» modalı | susdur → kart itir, sətir qalır; lent ünvanı bir dəfə göstərilir; `feed_extra` izahı ilə |
| U-06 | P1 | i18n: `i18n/en|ru/student-*.json`, `extract`, `build` | `tools/i18n.py stats` 100%; `lint` 72 məlum sətirdən artıq vermir |
| U-07 | P1 | A11y: `SCREENS`-ə `student-week`, `student-week-deadlines`, `student-week-warnings`, `student-week-move`, `student-home` (`test_a11y.py`, `tests/e2e/a11y.js`) | axe: 1280 və 390 px, açıq və tünd, heç bir pozuntu; status və səviyyə rəngsiz də oxunur |
| U-08 | P1 | `tests/e2e/week.js` | tam gediş: həftə → qəbul → köçür → siyahı → xəbərdarlıq → addım düyməsi → susdur → çat → lent; az/en/ru |

### Paket B5: miqyas, məxfilik, demo, sənəd, yekun

| № | P | Tapşırıq və fayllar | Qəbul meyarı |
|---|---|---|---|
| S-01 | P1 | `tools/queryplan.py` ssenari `planner` (200 000 blok, 30 000 xəbərdarlıq, 10 000 ayar; bütün marşrutlar, lent, üç iş); `tests/load/test_query_plans.py` | universitet bazasında 1000+ sətirli cədvəldə tam skan yoxdur |
| S-02 | P1 | Ölçü: `docs/perf/planner.md` | `week` p95 < 150 ms universitet bazasında; `planner.warnings` 200 dəyişən fənlə < 15 s, fənn başına yazı kilidi < 200 ms; `planner.digest` 200 tələbə < 5 s; `read` ssenarisi əvvəlki ölçüdən pis deyil (≥ 250 req/s, xəta 0) |
| P-01 | P1 | Export və silmə; `retention.purge` (bloklar 180 gün, `ok` sətirlər 30 gün) | `test_privacy.py`: export dörd cədvəli verir, silmədən sonra tələbənin sətri qalmır; 181 günlük blok təmizlənir |
| D-01 | P1 | `planner.service.seed_demo`, `store.seed_planner` (`seed_messaging`-dən sonra); `docs/DEMO.md` §13 | təzə demo: `aysel`-də 2 blok və bir `work` kartı, `s030`-da `watch`, `s109`-da `out`, `fidan`-da plan addımları; bildiriş, e-poçt, push yaranmır; mövcud testlərin sayları dəyişmir və ya düzəldilir |
| D-02 | P1 | Sənəd: `CLAUDE.md`, `docs/CODEMAP.md`, `SPEC.md` (modul id), `docs/handover.md`, `docs/privacy/data-inventory.md` | sənəddəki hər iddia kodda var (fayl:sətir) |
| D-03 | P1 | Yekun: `ruff`, `mypy`, `node --check`, i18n, matris, tam dəst, brauzer gedişi (1440 və 390 px, az/en/ru), prod tüstü testi; `docs/plans/student/acceptance.md` | hamısı yaşıl; prod rejimində demo səpini yoxdur, marşrutlar işləyir |

## 5. Yoxlama

Hər paketdə (port 5580–5589):

```bash
ruff check . && mypy
for f in frontend/js/*.js; do node --check "$f"; done
python tools/i18n.py lint && python tools/i18n.py stats
python tests/security/test_authz_matrix.py && git diff tests/security/matrix.json
python -m pytest tests/unit/test_planner_domain.py tests/integration/test_planner_*.py tests/security/test_planner_security.py -q
python -m pytest -q                                   # paketdə bir dəfə
```

B3: `python -m pytest tests/unit/test_planner_eval.py -q` (30 sualdan ≥ 28). B4: `npm ci --prefix tests/e2e`, sonra
`python -m pytest tests/integration/test_a11y.py -q` və `tests/e2e/week.js`. B5: `python tools/queryplan.py --dataset
university`, `python tools/loadtest.py --scenario read --users 300 --seconds 30 --dataset faculty`, təzə demo ilə
brauzer gedişi.

Təhlükəsizlik yoxlaması (ayrıca agentlə, hər tapıntı təkzib cəhdindən sonra): yad id, rol sərhədi, lentdə və push-da
sızma, modelə gedən mətn, GET yazısı, susdurulmuş növün bildirişi, sorğu sayı.

## 6. Paketlər və ardıcıllıq

B1 → B2 → B3 → B4 → B5. B2 və B3 ayrı fayllardadır (`warnings.py`, `chat.py`); ortaq nöqtə `routes.py` və
`matrix.json`-dur. B4 B1–B3-ün API-sinə söykənir. B5 hamısından sonradır. Hər paketin sonunda commit və push.

## 7. Bu proqramda edilmir (və səbəbi)

- Şəxsi tapşırıq əlavə etmək (D19): tələb real sətirlərdir.
- Birdəfəlik `.ics` yüklənməsi: lent kifayətdir (§1.19).
- Müəllimin tapşırığa «təxmini saat» sahəsi: classwork-un modelidir; D8 qaydası səhifədə yazılır (qərarlar §8).
- Xəbərdarlığın müəllimə, dekanlığa göstərilməsi: Radar öz ekranında qalır (§3 qərarlar).
- Xarici LLM: razılıq mətni cədvəl sətirlərini əhatə etmir (D16).
- Demo imtahan: yan təsirləri var (§1.7).
- Xəbərdarlığın davamiyyətə təsirinin ölçülməsi: pilot məlumatı tələb edir.

## 8. Qalan risklər

- Zəhmət saatı təxminidir; pilotda tələbələrin qəbul etdiyi blokların payı ilə yoxlanmalıdır.
- `attendance` və `score` 10 dəqiqəyədək gecikir; davamiyyət və qiymət səhifələri canlıdır.
- S3 ağır xəbərdir; mətni sahib təsdiqləməlidir (P2, ayrıca söndürülə bilər: `score` növü susdurulur).
- Plan addımlarının avtomatik işarəsi həftə səhifəsində köhnə qala bilər (§1.9).
- `content` proqramı ilə ortaq fayllarda birləşmə toqquşması gözlənilir (§1.18).
