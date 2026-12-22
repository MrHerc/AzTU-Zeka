# Messaging (Task 52): yekun qəbul

Tarix: 2026-12-22. Budaq `claude/tender-meitner-avsvvh-messaging`. Yoxlanan baza: `58f8d33` (24 təsdiqlənmiş tapıntının
düzəlişi). Bu sənəd B5-in əvvəlki qəbul qeydini (`a8042e5`) əvəz edir.

## Hökm: KEÇDİ (PASS)

Açıq təhlükəsizlik və ya funksional qüsur yoxdur. Bütün qapılar yaşıldır. Gəzintidə bir kosmetik qüsur tapıldı və düzəldi
(§3.6). Bir test boşluğu bağlandı (§5, MSA-08).

## 1. Budaq

| Yoxlama | Nəticə |
|---|---|
| `git status` | Bu sənəd və §3.6, §5-in düzəlişləri commit olunub. İş ağacı təmizdir. |
| HEAD push olunub | `origin/claude/tender-meitner-avsvvh-messaging` = HEAD (commit-in özü bu sənədlə gedir). |

## 2. Qapılar

| Əmr | Nəticə |
|---|---|
| `ruff check .` | All checks passed! |
| `mypy` | Success: no issues found in 165 source files |
| `node --check frontend/js/*.js` | 44 fayl, 0 xəta |
| `python tools/i18n.py stats` | en və ru: ui 3728/3728, server 1858/1858, content 1520/1520 (100 %) |
| `python tools/i18n.py extract`, `build` | Tərcüməsiz hissə 0, problem 0. Yeni açar yoxdur: düzəliş mövcud açarı işlədir. |
| `python tools/i18n.py lint` | 63 tapıntı (hədd 72). Baza `9aee4f5`-də də 63-dür. Siyahılar sətir nömrəsiz eynidir: yeni tapıntı yoxdur. |
| `tests/security/test_authz_matrix.py` | 3 passed. 446 marşrut, matris dəyişməyib. |
| `python tools/queryplan.py --dataset university` | §2.1-ə bax. |
| `python -m pytest -q` (tam dəst, `58f8d33`) | 3684 passed, 5 skipped, 0 failed, 27 dəq 48 s, çıxış 0. Buraxılan 5 test köhnədir (SEB vektorları, adminin oxuma ssenarisi). |
| Düzəlişlərdən sonra təsirlənən testlər | `test_messaging_page.py`, `test_messaging_direct.py`, `test_a11y.py`: 105 passed (10 dəq 31 s). |

### 2.1 Sorğu planları

Çıxış 0, 33 s. 16 ssenari, 17 584 ifadə, 103 ekran sorğusu, messaging-in 33 marşrutu. Messaging cədvəlləri
universitet miqyasındadır: `conversation_messages` 200 016, `message_terms` 600 186, `conversations` 21 085,
`conversation_members` 40 168, `channel_reads` 30 160, `message_reports` 3 001. Skan yalnız `leader` ssenarisindədir.
Bu ssenari rəhbərliyin məcmu göstəriciləridir və alət onu qəsdən istisna edir (`tools/queryplan.py:806`). Onun skanları
tutor, jurnal və kurs cədvəllərinindir (`messages`, `grades`, `attendance`, `courses` və s.), messaging-in deyil. Qalan 15 ssenaridə (messaging və hər rolun ekranları daxil) 1 000
sətirdən böyük cədvəldə skan yoxdur.

## 3. Brauzer gəzintisi

Təzə nüsxə: `git archive HEAD` → `/tmp/claude-0/s/806723227989/scratchpad/messaging/acc`, yeni `ZEKA_DATA`, demo səpildi,
port 5522. Chromium (Playwright). Skriptlər sessiyanın müvəqqəti qovluğundadır: `walk-acc.js`, `walk-acc2.js`,
`walk-acc3.js`. Ekran şəkilləri `shots-acc/`-dadır.

Demo girişi müəllimi yalnız `rauf` kimi açır (`user` yalnız tələbə üçündür). Ona görə ikinci qrupun müəllimi `t00`
(yalnız KM-25-1) üçün sessiya sətri test məqsədilə bazaya birbaşa yazıldı. Tətbiqin kodu dəyişmədi.

### 3.1 Sinif söhbəti (az/en/ru × 1440/390, altısı da)

| Addım | Nəticə |
|---|---|
| Rauf «Siniflərim»dən ELM-2105 · İT-25-1 sinif söhbətini açır | Uğurlu, söhbət 4 |
| Söhbəti «Dayandırılıb: yalnız müəllim yazır» edir | PUT 200 |
| Fayl əlavə edib yazır | Yükləmə bitdi, göndəriş 201 |
| Aysel faylı görür | Fayl çipi `download` ilə. Yanında «yoxlanılmayıb» / «not scanned» / «не проверено». Cavab `Content-Disposition: attachment`, `application/octet-stream`. |
| Dayandırılmış söhbətdə Aysel yaza bilmir | Yazı sahəsi yoxdur, qeyd var: «Sinif söhbətində hazırda yalnız müəllim yazır» (en, ru tərcüməsi ilə) |
| Rauf cavaba icazə verir («Açıq») | PUT 200. Aysel-in yazı sahəsi səhifəni yeniləmədən açılır. |
| Aysel cavab yazır, Rauf görür | Uğurlu, sorğu ilə 12 s ərzində |
| 390 px-də üfüqi sürüşmə | 0 |

### 3.2 1:1 söhbət, oxundu qeydi, nişanlar (altı dil/enlik birləşməsi)

| Addım | Nəticə |
|---|---|
| Aysel «Yeni mesaj» → «Rauf» → «Yaz» | Rauf ilə söhbət açılır (demo səpintisindəki söhbət 1, yenisi yaradılmır) |
| Rauf əsas səhifədədir, Aysel yazır | Rauf-un «Mesajlar» nişanı artır (məs. 1 → 2) |
| Rauf söhbəti açır | Mesajı görür. Nişan sönür. |
| Aysel-də oxundu qeydi | «Oxundu» / «Read» / «Прочитано» görünür |
| Aysel əsas səhifəyə keçir, Rauf cavab yazır | Aysel-in nişanı 1 olur. Söhbəti açanda cavab görünür, nişan sönür. |
| Üfüqi sürüşmə | 0 |

### 3.3 Qəbul saatları

| Addım | Nəticə |
|---|---|
| Rauf birdəfəlik aralıq dərc edir (30 dəq, 1 yer) | 200, altı birləşmənin hamısında |
| Aysel iki yer götürür, birini ləğv edir (az 1440) | 200, 200, ləğv 200. Qalan: `booked`, ləğv olunan: `cancelled`. Boşalan yer yenidən təklif olunur. Müəllim mövzunu öz səhifəsində görür. |
| Qalan beş birləşmə | Hər birində başqa tələbə (s001, murad, s006, s008, s011): iki yer 200, ləğv 200, yer boşalır, müəllim mövzunu görür, sürüşmə 0. |

Aysel-in eyni gün təkrar cəhdləri qaydaya görə rədd olundu: bir müəllimlə ən çox 2 gələcək görüş (400) və saatda 10
yazılış/ləğv (429, MSA-44). Bu, qüsur deyil.

### 3.4 Sərhədlər

| Yoxlama | Nəticə |
|---|---|
| İkinci qrupun müəllimi (`t00`) Aysel-ə yaza bilmir | `POST /api/messaging/conversations {user_id: Aysel}` → 404. «Yeni mesaj» axtarışında «Aysel» yoxdur («Heç kim tapılmadı»). Söhbət 1 və 4 → 404, səhifədə mətn yoxdur. Öz qrupunun tələbəsi (Murad Əhmədov, KM-25-1) təklif olunur. |
| Tələbə başqa tələbəyə yaza bilmir | `POST … {user_id: s001}` → 404. «Murad» axtarışında tələbə yoxdur. Səbəb `decisions.md` §3-dədir (Classroom və Teams for Education kimi: tələbələr arası şəxsi kanal moderasiyasız açılmır). |

### 3.5 Şikayət və tədris hissəsi

| Addım | Nəticə |
|---|---|
| Aysel Rauf-un cavabından şikayət edir | 201 |
| Tədris hissəsinin siyahısı | Mətn yoxdur |
| Şikayət səhifəsi, səbəbsiz | «Aç» bağlıdır. Səhifədə və `GET /reports/{id}`-də mətn yoxdur. |
| Səbəb yazılıb «Aç» | Surət açılır, şikayət olunan mesaj var. Audit: `messaging_review` · `#1 · <səbəb>`. |
| Ümumi oxuma | Tədris hissəsi söhbəti oxuya bilmir (`GET /conversations/1` → 403), axtarış 403. |

Surətdə şikayət olunan mesajdan əvvəl və sonra 5 mesaj da var (MSA-14, plan qərarı). 1:1-də hər iki tərəf adı ilə
yazılır. Kanalda başqa müəlliflər «Üzv 1», «Üzv 2» olur, onların faylları surətə düşmür. Real praktikada da (Teams,
Slack) şikayət kontekstlə baxılır. Bu, «yalnız şikayət olunan mesaj» tələbinin planla razılaşdırılmış formasıdır.

### 3.6 Bildirişlər, push, e-poçt

| Yoxlama | Nəticə |
|---|---|
| Push abunəliyi (Rauf, Aysel) | 200 |
| 1:1 mesajın push-u (oxunmadan əvvəl) | `kind=dm`, başlıq «Şəxsi mesajlar», gövdə boş, keçid `/messages/1`. Göndərənin adı da yoxdur. |
| Portal bildirişi | «Aysel Məmmədova sizə yazdı», gövdə boş |
| Sinif söhbətinin bildirişi | «ELM-2105: sinif söhbətində yeni mesaj», gövdə boş |
| Mesaj mətni bazanın bildiriş cədvəllərində | `push_outbox`, `outbox`, `notifications`, `notify_fanout`-da `ACC…` işarəli mətnlərin heç biri yoxdur |
| E-poçt | `dm` və `channel` e-poçtla getmir (`EMAIL_OFF`). Gündəlik xülasədə yalnız saylar var (`messaging.digest`). Demo-da SMTP yoxdur: `outbox` boşdur. Xülasənin mətnsiz olması testlə yoxlanır (`test_messaging_notify.py`). |
| Oxunduqdan sonra | Gözləyən push geri götürülür (`withdraw_own`) |

### 3.7 Ekranlar (az/en/ru × 1440/390)

Hər birləşmədə 10 ekran, cəmi 60: tələbənin gələn qutusu, şəxsi söhbəti, sinif söhbəti, qəbul saatları; müəllimin gələn
qutusu, sinif söhbəti, qəbul saatları; tədris hissəsinin şikayət siyahısı və şikayəti; dekanlığın statistikası.

- Heç bir ekranda üfüqi sürüşmə yoxdur.
- Konsol xətası, səhifə xətası və 5xx yoxdur.
- en və ru-da azərbaycanca hərf yalnız verilənlərdə qalır: şəxs adları, qrup kodu (İT-25-1) və «Zəka Radar» adı.

### 3.8 Tapılan kosmetik qüsur və düzəlişi

Tələbə görüşü ləğv edəndə təsdiq pəncərəsinin iki düyməsi eyni idi: «Ləğv et» və «Ləğv et» (en «Cancel / Cancel», ru
«Отменить / Отменить»). Hansı düymənin görüşü ləğv etdiyi bilinmirdi.

- Düzəliş: `frontend/js/office-hours.js` təsdiq düyməsini «Görüşü ləğv et» edir (mövcud açar: en «Cancel the meeting», ru
  «Отменить встречу»).
- Test: `tests/e2e/messaging.js` tələbənin ləğv pəncərəsinin düymələrini oxuyur və pəncərəni bağlayır;
  `test_office_hours_seats_a_booking_and_a_closed_day_with_its_reason` `["Ləğv et", "Görüşü ləğv et"]` gözləyir. Köhnə
  kodda iki «Ləğv et» olduğu üçün test düşür.
- Eyni nümunə `radar.js:216` və `services.js:393`-də də var. Onlar messaging-in faylları deyil (cleanup-a ötürülür).

## 4. Prod yoxlaması

`ZEKA_MODE=prod`, təzə `ZEKA_DATA`, qiymət dəftərinin açarı data qovluğundan kənarda (`ZEKA_INTEGRITY_KEY_FILE`), port 5523.

| Addım | Nəticə |
|---|---|
| `manage.py migrate` | 0001–0524 tətbiq olundu (0520–0524 daxil) |
| `manage.py create-admin --username accadmin` | Admin yarandı, müvəqqəti parol bir dəfə göstərildi |
| `/healthz` | 200 |
| `POST /api/auth/demo` | 404 (prod-da demo marşrutu yoxdur) |
| Girişsiz `GET /api/messaging/conversations` | 401 |
| Parolla giriş | 200, `must_change: true`, `scope: mfa_enroll` |
| İkinci addım qoşulmadan admin marşrutları | 403 «Əvvəlcə ikinci addımı tamamlayın» |
| Parol dəyişməsi, TOTP qoşulması | 200, 200 (bərpa kodları verildi) |
| `GET /api/admin/messaging` | 200, yalnız saylar: hamısı 0 (demo verisi yoxdur) |
| Admin gələn qutusu və şikayətlər | 403, 403 (admin mesaj oxumur) |
| `/api/admin/settings` → `messaging` | `enabled`, `student_dm`, `read_receipts`, `edit_minutes: 15` |
| `#/admin/settings` brauzerdə, 1440 və 390 | «Mesajlaşma» kartı görünür. «DEMO» yoxdur, «Mesajlar» menyusu yoxdur, sürüşmə 0, xəta yoxdur. |
| `manage.py status` | Açar oxunur. Xəbərdarlıqlar gözlənilir: ikinci admin, SMTP və kənar qovluqlar qurulmayıb (`docs/runbooks/integrity.md`). |

## 5. Təhlükəsizlik düzəlişləri (`security-amendments.md`)

40 düzəliş var: MSA-01…24, 30…37, 40…44, 50…52. Hamısının testi var və tam dəstdə keçir.

- 38-i test fayllarında öz id-si ilə anılır (`tests/integration/test_messaging_*.py`, `tests/security/test_messaging_authz.py`,
  `tests/unit/test_messaging_domain.py`, `tests/e2e/messaging.js`, `tests/load`).
- MSA-08 (təkrar göndərmə): `test_a_retry_with_the_same_key_writes_one_message`. Plan «bir sətir, bir bildiriş» istəyirdi,
  test yalnız sətri sayırdı. Bildiriş sayı əlavə olundu. Yük ssenarisində dublikat 0-dır (`docs/perf/messaging.md`).
- MSA-34 (sənəd): `test_privacy.py` (INVENTORY) və SC-04-ün sənəd yoxlaması (`docs/privacy/data-inventory.md`, məxfilik
  bildirişi, `docs/runbooks/messaging-moderation.md`).

## 6. Açıq qüsurlar

Təhlükəsizlik: yoxdur. Funksional: yoxdur.

## 7. Yoxlanmayanlar və qalan risk

- Gəzinti yalnız Chromium-da və açıq temada aparılıb. Tünd tema `test_a11y.py`-dədir.
- İkinci qrupun müəllimi demo girişi ilə açıla bilmir. Onun sessiyası bazaya birbaşa yazıldı.
- E-poçt xülasəsi real SMTP ilə göndərilməyib. Onun mətnsiz olması yalnız testlə yoxlanıb.
- Push real push xidmətinə çatdırılmayıb (şəbəkə yoxdur). Yoxlanan, növbədəki yükdür.
- `chat` yük ssenarisi bu qəbulda təkrarlanmayıb. Son ölçü `docs/perf/messaging.md`-dədir.
