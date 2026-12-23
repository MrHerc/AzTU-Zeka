# Runbook: qiymət dəftəri və rolların ayrılması (Task 49)

Kod: `backend/zeka/core/ledger.py` (açar, MAC), `backend/zeka/modules/journal/service.py` (`_events`, `ensure_baseline`),
`backend/zeka/modules/integrity/` (xəbərdarlıqlar, köklər, gecə yoxlaması `check.py`, audit ixracı `export.py`). Miqrasiyalar:
`0490` (dəftər, köklər), `0493` (audit konteksti, xəbərdarlıqlar), `0495` (step-up), `0496` (qrantların əhatəsi, admin rolunun
ayrılması), `0497` (yoxlamaların nəticəsi, xəbərdarlığın yüksəldilməsi, e-poçt həddi). Testlər: `tests/unit/test_ledger.py`,
`tests/unit/test_integrity_rules.py`, `tests/integration/test_grade_ledger.py`, `tests/integration/test_integrity_*.py`,
`tests/security/test_grade_integrity.py`.

Hücum reqressiyası: `tests/security/test_grade_integrity.py` (V1–V9, S1, N1–N10, SA-18), tam dövr:
`tests/integration/test_integrity_e2e.py`. Müdaxilə məşqi bu sənədin sonundadır.

## Qiymət dəftəri nədir

Balın, yekunun, davamiyyətin və açılış saatının hər yazısı `grade_events` cədvəlinə bir sətir əlavə edir: kim (`actor_id`,
`actor_role`, sessiya izi, sorğu ID-si), nə vaxt, köhnə və yeni dəyər, səbəb. Hər sətrin `mac` sahəsi bütün sütunların
(əvvəlki sətrin `mac`-ı daxil) HMAC-SHA256-sıdır. Açar bazada deyil: bazanı dəyişən şəxs düzgün sətir yaza bilmir, sətri
silmək və ya dəyişmək zənciri qırır. Cədvəl yalnız əlavə olunur (triggerlər), ünvan (IP) zəncirdə saxlanmır, auditdədir.

Dəftər bazanın ömründə bir dəfə başlayır: ilk başlanğıcda `genesis` (hər cədvəlin sətir sayı və SHA-256-sı) və mövcud
qeydlərin `baseline` hadisələri, sonra kök. Sonrakı başlanğıclar heç vaxt baza hadisəsi yazmır.

## Açar

```bash
(umask 277; echo "k1:$(openssl rand -hex 32)" > infra/secrets/integrity.key)   # sahibi 10001: chown 10001:10001
```

- Fayl `kid:hex` sətirləridir; `#` ilə başlayan sətir şərhdir. Sonuncu sətir imzalayır, əvvəlkilər köhnə hadisələri yoxlayır.
- Hər açar ən azı 32 təsadüfi bayt (64 hex simvol). Prod açarsız, qısa və ya təkrarlanan açarla, demo açarı ilə, başqalarının
  oxuya bildiyi faylla (400 və ya 600 olmalıdır) və ya açar `ZEKA_DATA` daxilində olanda başlamır və səbəbini yazır.
- Eyni açar verilmiş sənədləri və dərc olunmuş sillabusları imzalayır, ikinci faktorun açarlarını şifrələyir (`0550`).
- Açar backupa girmir (data qovluğundan kənardadır). Kağız və ya şifrəli nüsxəsi seyfdə saxlanır. Açar itsə: dəftəri yoxlamaq
  olmur, bütün əvvəlki sənədlər `/verify`-da «Sənəd dəyişdirilib» göstərir, ikinci faktorun kodları keçmir (bərpa kodları keçir,
  qalanlarına administrator sıfırlama verir). Backupdan bərpa açarın həmin nüsxəsi ilə birlikdə aparılır.
- `0550`-dən əvvəlki bazanı yüksəldəndə: miqrasiyanın `backups/pre-0550-*.db` nüsxəsində və daha köhnə backuplarda ikinci
  faktorun açarları hələ açıqdır. Yüksəltmə yoxlanandan sonra `pre-0550` nüsxəsini silin.
- Açarın dəyişdirilməsi: fayla yeni sətir əlavə edin (`k2:...`), köhnəni silməyin, tətbiqi yenidən başladın. Yeni hadisələr
  `k2` ilə imzalanır, köhnələr `k1` ilə yoxlanır.
- Demo bazası öz açarını `data/integrity.key`-də özü yaradır; bu fayl prod-da qəbul olunmur.

## Dəftər yoxa çıxıb

Zəncir boşdursa, amma kök (`integrity_roots` və ya `ZEKA_INTEGRITY_SINK` qovluğundakı `roots.jsonl`) varsa, tətbiq dəftəri
yenidən başlatmır: qiymət, davamiyyət və açılış saatı yazıları 503 verir, tədris hissəsinə, rəhbərliyə və təhlükəsizlik
əlaqəsinə kritik xəbərdarlıq gedir. Bu, bazaya birbaşa müdaxilə və ya yanlış bərpa deməkdir. Ən son backupu yoxlayın
(`docs/runbooks/backup.md`), insidenti `docs/runbooks/incident.md` üzrə aparın; dəftəri əl ilə boşaltmayın və yenidən başlatmayın.

## Rollar: admin texniki roldur

- Administrator bal, davamiyyət, açılış saatı, imtahan istisnası, cədvəl bağlama, tarixçənin uzlaşdırılması və nəzarətçi
  əməli yazmır; bunları oxuyur.
- Bir hesab administrator rolunu akademik rolla (müəllim, kafedra müdiri, dekanlıq, tədris hissəsi) birlikdə daşımır: nə
  əsas rol, nə qrant kimi. Marşrut 409 verir, baza triggeri (`0496`) birbaşa yazını rədd edir.
- Kafedra müdiri və dekanlıq qrantı həmişə əhatə ilə verilir (fakültə, kafedra və ya fənn). Tədris hissəsinin əhatəsiz qrantı
  bütün universitet deməkdir.

`python backend/manage.py status` bu qaydalardan əvvəl yazılmış qrantları sayır:

| Sətir | Mənası | Nə etməli |
|---|---|---|
| `unscoped grants: N` | Əhatəsiz kafedra müdiri və ya dekanlıq qrantı. Artıq heç nəyi örtmür | Qrantı silin, əhatəli yenisini verin |
| `admin with academic role: N` | Administrator rolu akademik rolla bir hesabda. Hesab akademik rolda işləmir (403) | Rollardan birini götürün; akademik iş üçün ayrı hesab |

## Mühit dəyişənləri və fayllar (prod)

| Dəyişən | Nə | Tələb |
|---|---|---|
| `ZEKA_INTEGRITY_KEY_FILE` | Dəftərin açarı | 0400/0600, `ZEKA_DATA`-dan kənar, backupa girmir (`infra/backup.sh` yalnız bazanı və yükləmələri götürür) |
| `ZEKA_INTEGRITY_SINK` | Köklərin kənar qovluğu: `roots.jsonl` | Başqa diskdə və ya hostda, simvolik keçid deyil, `ZEKA_DATA`-dan kənar, 0700 |
| `ZEKA_AUDIT_SINK` | Audit ixracının qovluğu: `audit.jsonl` | Eyni qaydalar |
| `ZEKA_AUDIT_SYSLOG` | İstəyə görə `host:port` (UDP syslog) | Xətası işi dayandırmır, saatda bir dəfə auditə yazılır |
| `ZEKA_SECURITY_CONTACT` | Təhlükəsizlik əlaqəsinin e-poçtu | Kritik xəbərdarlıqlar və gündəlik kök ona gedir |
| `ZEKA_SMTP_*` | E-poçt | Olmasa kök və xəbərdarlıq e-poçtla getmir: `status` və `ops.check` bunu yazır |
| `BACKUP_DIR`, `BACKUP_KEY_FILE` | 7-ci bənd: ən son backup dəsti canlı dəftərlə tutuşdurulur. Veb konteynerində backup açarı yoxdur (`infra/compose.yml`): orada gecə yoxlaması bu bəndi `skipped` yazır. Müqayisəni backup işi özü aparır: hər yeni dəstdən əvvəl ən son dəsti açır; dəst artıq canlı zəncirin prefiksi deyilsə çıxış 6 və kritik `check_backup` xəbərdarlığı | Açılış 0700 müvəqqəti qovluğa, işdən sonra silinir |

Baza faylı (`campus.db`) 0600 və ya 0640 olmalıdır (backup qrupu oxuya bilər). Kənar qovluqları başqa host yazırsa yaxşıdır;
eyni hostdadırsa fayla `chattr +a` qoyun (yalnız əlavə): kökləri silmək üçün root lazım olur.

```bash
install -d -m 700 -o 10001 /srv/zeka-roots /srv/zeka-audit        # app istifadəçisi 10001
touch /srv/zeka-roots/roots.jsonl /srv/zeka-audit/audit.jsonl && chown 10001 /srv/zeka-*/*.jsonl && chmod 600 /srv/zeka-*/*.jsonl
chattr +a /srv/zeka-roots/roots.jsonl /srv/zeka-audit/audit.jsonl  # yalnız əlavə: köhnə sətir dəyişmir, silinmir
```

## Dövri işlər

| İş | Nə vaxt | Nə edir |
|---|---|---|
| `integrity.check` | Hər gecə 03:00 (Bakı). Açıq imtahan varsa 30 dəqiqədən bir yenidən | Açıq yekunları təqvimə görə yeniləyir (keçirilmiş dərslər), sonra 7 yoxlama; nəticə `integrity_checks`-də, hər uyğunsuzluq xəbərdarlıq |
| `integrity.root` | Hər gün 00:10 | Dünənki kök: `integrity_roots`, `roots.jsonl`, tədris hissəsinə və təhlükəsizlik əlaqəsinə e-poçt. Dəyişiklik olmayan gün də. Əvvəl çatdırılmayan kökləri yenidən göndərir |
| `integrity.alerts` | Saatda bir | 3 gün qəbul edilməyən yüksək xəbərdarlıq rəhbərliyə; saat ərzində həddən artıq olan xəbərdarlıq e-poçtlarının icmalı |
| `audit.export` | 30 saniyədən bir | Yeni audit sətirləri və dəftərin başı `audit.jsonl`-ə (və syslog-a); hələ kənara yazılmamış köklər `roots.jsonl`-ə |

Cədvəlin bağlanması, düzəlişin tətbiqi, semestrin bağlanması, dəftərin başlanğıcı və bərpa ayrıca kök verir. Kökün sətri
kənar qovluğa yalnız əməlin tranzaksiyası yazılandan sonra gedir (sorğunun sonunda; qalmışsa `audit.export`): geri qaytarılmış
əməlin kökü heç vaxt kənarda qalmır. Aşkarlanmayan
pəncərə: ən çox 30 saniyə və işin gecikməsi (audit ixracındakı baş).

## Gecə yoxlaması

```bash
python backend/manage.py integrity-check                  # 0 təmiz, 1 uyğunsuzluq, 2 baza və ya açar yoxdur
python backend/manage.py integrity-check --json           # bütün nəticə
python backend/manage.py integrity-check --root <64 simvol>   # e-poçtdakı kök zəncirdə varmı
python backend/manage.py integrity-check --backup backups/zeka-YYYYMMDD-HHMMSS.enc
```

Əmr bazanı yalnız oxuma rejimində açır (`mode=ro`, `query_only`) və heç nə yazmır. Demo bazasının açarı yoxdursa yenisini
yaratmır (çıxış 2). Gecə 00:00–03:00 arasında əl ilə işlədilərsə, açıq yekunlar həmin gün keçirilmiş dərslərə görə hələ
yenilənməyib: «finals» bəndində fərq ola bilər; iş bunu 03:00-da özü yeniləyir.

| Bənd | Nəyi yoxlayır | Tapıntı nə deməkdir |
|---|---|---|
| `chain` | Hər hadisə ardıcıl, əvvəlkinə bağlı, MAC-ı məlum açarla düzgün; qoruyucu triggerlərin və cədvəllərin mətni (SHA-256) | Hadisə dəyişdirilib, silinib, arasına yazılıb; trigger silinib və ya eyni adla boşaldılıb (`WHEN 0`); jurnal cədvəlinə yeni trigger |
| `roots` | `integrity_roots`, `roots.jsonl`, `audit.jsonl`-dəki başlar və `--root` zəncirdə eyni MAC ilə var | `beyond_head`: zəncirin quyruğu kəsilib; `anchor_differs`: zəncir yenidən yazılıb; `sink_link`: kənar faylın sətri dəyişib |
| `state` | Hadisələrin təkrarı = bal, yekun, davamiyyət, açılış cədvəlləri; cədvəllərin vəziyyəti, əlavə vərəqin tələbələri, bağlanmış semestrlər və hər kilid hadisələrin (`submit`, `return`, `close`, `retake`, `unlock`, `lock`, `term_close`) dediyinə bərabərdir | `differs`, `no_event`, `row_missing`: hadisəsiz yazı (son qanuni yazan və vaxt sətirdədir); `statement_reopened`: bağlanmış cədvəl triggerlərin arxasında açılıb; `sheet_unknown`, `sheet_members_differ`: hadisəsiz vərəq və ya tələbə; `term_reopened`, `term_close_unknown`; `lock_missing`, `lock_unknown`: hadisəsiz silinmiş və ya əlavə olunmuş kilid |
| `finals` | Açıq yekun = indi hesablanan; bağlı yekun = tələbənin nəticə verən son cədvəlinin dondurulmuş sətri (təkrar imtahana gəlməmək əvvəlki nəticəni saxlayır) | Sxem və ya dondurulmuş sətir dəyişdirilib |
| `exams` | Onlayn imtahanın jurnaldakı balı = imtahan zəncirinin dediyi (buraxılış, yenidən qiymətləndirmə, düzəliş) | Bal jurnalda əl ilə dəyişib (V1-in izi). `exam-verify` də bunu göstərir (`JOURNAL`) |
| `documents` | QR cədvəli və transkript (transkript növlü müraciətin sənədi) öz payload-ına; qüvvədə olan cədvəl indiki sətirlərə, qüvvədə olan transkript yekunlara uyğundur | Sənəd və ya qeyd dəyişib. Düzəliş köhnəltdiyi transkripti yenisi ilə əvəz edir (`/verify` «əvəz olunub»); bu qaydadan əvvəl köhnəlmiş transkript tapıntı deyil, qeyd kimi göstərilir |
| `backup` | Ən son backup dəstinin zənciri canlının prefiksidir, bağlı cədvəl sətirləri eynidir | `backup_ahead`: canlı zəncir backupdan qısadır; `statement_row_differs` |

Uyğunsuzluq xəbərdarlıqdır (`check_*`). Zəncir, kök, vəziyyət və backup tapıntısı kritikdir: tədris hissəsinə, rəhbərliyə və
təhlükəsizlik əlaqəsinə gedir, administratora yox. Cavab: `docs/runbooks/incident.md`; bazanı «düzəltməyə» çalışmayın, əvvəlcə
nüsxəsini götürün.

## Xəbərdarlıqlar

Qaydaların siyahısı və ciddiliyi: `backend/zeka/modules/integrity/domain.py` (`RULES`). Yazı anında yoxlananlar: administrator
aktor (kritik), fənni örtməyən yazan, bir sorğuda ≥ 20 və ya saatda ≥ 50 dərc olunmuş balın dəyişməsi, 23:00–06:00 arası
dərc olunmuş balın dəyişməsi, yekunun «kəsr»dən keçidə dönməsi, semestr başlayandan sonra müəllimin dəyişməsi. Qalanları öz
əməlindədir (bağlanmış cədvəl, idxal, parol, MFA, SSO, işçi hesabı, limit, sessiya, sxem).

- Eyni qayda, aktor və fənn saat ərzində açıq qaldıqca bir sətirdir, sayğacla. Qəbul edilmiş xəbərdarlığın üstünə sayılmır:
  həmin əməl yenə olsa yeni açıq xəbərdarlıqdır.
- Gecə yoxlaması başa çatmırsa (`check_failed`) bir açıq xəbərdarlıq olur; o qəbul edilənə qədər təkrar uğursuzluq yeni sətir
  açmır. Administrator bunu işlərin uğursuzluq sayından və 36 saatlıq `ops.check` yoxlamasından görür.
- Xəbərdarlıqları, yoxlamaları və kökləri universitet əhatəli tədris hissəsi, rəhbərlik və administrator görür; fakültə
  əhatəli tədris hissəsi yalnız öz fakültəsinin fənlərinin dəftərini oxuyur (403).
- E-poçt: bir şəxsə saatda ən çox 10; artığı növbəti saatda bir icmal. Kritik həmişə ayrıca gedir. Portalda siyahı tamdır.
- Qəbul: `/academic/integrity`, tədris hissəsi, qeyd məcburidir (ən azı 10 simvol), öz əməlinin xəbərdarlığı yox.
- 3 gün qəbul edilməyən yüksək xəbərdarlıq rəhbərliyə bir dəfə çatdırılır.
- E-poçt mətnində yalnız qayda və fənn kodu var: bal, tələbənin adı, səbəb yoxdur.

## Audit

`/admin/audit` (admin, rəhbərlik): istifadəçi, əməliyyat, obyekt, tarix aralığı, IP, sorğu ID-si üzrə süzgəc, 100 sətirlik
səhifə, CSV (hər xana cədvəl proqramı üçün təhlükəsiz). Bir şəxsin sətirlərinin oxunması özü auditə düşür. Qiymət dəftərinin
sətrindəki sorğu ID-si audit sətrini (IP-ni) tapır. `audit.jsonl`-in hər sətri əvvəlkinin SHA-256-sını daşıyır; hər sətir
çatdığı audit id-sini (`cursor`) yazır, iş oradan davam edir: iki dəfə işləsə fayl dəyişmir.

## Rədd edilmiş cəhdlər

Jurnala, imtahana, akademik qeydə, bütövlük ekranına, administrasiyaya, struktura, sillabusa, dərsə və tapşırığın
qiymətləndirilməsinə rədd edilmiş hər yazı (4xx: 403, 404, 409, 400; 401 və 429-dan başqa) sorğunun öz tranzaksiyası geri
qaytarılandan sonra audit sətri yazır: `action='refused'`, kim, hansı rolda, sessiya izi, IP, sorğu ID-si və cavab
(`PUT /api/journal/courses/14/grades → 403 statement_closed`). İkinci administratorun təsdiqini tələb edən 409 da belədir.
Cavabın `X-Request-Id` başlığı sətri tapır. Audit yalnız əlavə olunduğu üçün bir şəxsin rədd edilmiş cəhdləri dəqiqədə ən çox
30 sətir yazır (`LIMITS["refusal_trace"]`, bütün worker-lər üçün bir sayğac): ilk 30-u cəhdin özünü göstərir. Ekranda: **Audit jurnalı** → Əməliyyat «Rədd edilmiş yazı cəhdi». Bir şəxsin
qısa müddətdə çoxlu rədd edilmiş cəhdi (xüsusən başqa fakültənin id-ləri ilə 404) yoxlama səbəbidir: sessiyalarına baxın
(`/admin/audit`, IP və sorğu ID-si), lazım olsa hesabı dayandırın.

## Xarici süni intellekt

Prod-da tutor və digər modullar xarici LLM-ə heç nə göndərmir: `config.json`-da və ya `AZTU_LLM_*`-da provayder açarı qalsa
da. Yalnız `ZEKA_EXTERNAL_LLM=1` (operatorun ayrıca qərarı, sahibin icazəsi ilə) onu açır; onda da tələbənin cari mətnə
razılığı və məxfilik bildirişində adı çəkilən xidmət lazımdır. Bal, dəftər, xəbərdarlıq və səbəb mətnləri heç bir sorğuya
qoyulmur: tutor yalnız fənn materiallarını, sualı və söhbət tarixçəsini (maskalanmış) göndərir. Buraxılışda dəyişən
qoyulmur (qərar: «buraxılışda söndürülü»).

## Bazadan bərpadan sonra

Backupdan bərpa edilmiş bazanın zənciri kənar köklərdən qısadır: `integrity-check` çıxış 1 (`beyond_head`) verir. Bərpanı
qeyd edin:

```bash
python backend/manage.py integrity-restore --by <istifadəçi> --reason "Disk xarab oldu: 19.12 03:00 nüsxəsindən bərpa"
```

Əmr `restore` hadisəsi yazır (kim, niyə, hansı hadisədən, itən son kök, hostdakı OS istifadəçisi), kök göndərir və tədris
hissəsinə, rəhbərliyə, təhlükəsizlik əlaqəsinə xəbərdarlıq edir. Sonra yoxlama itən aralığı «bərpa» kimi ayrıca göstərir,
təmiz saymır. Başın altındakı kənar kök zəncirlə uyğun gəlmirsə əmr imtina edir (çıxış 1): bu bərpa deyil, müdaxilədir.

## Bazaya giriş

Oxuyan əmrlər (`status`, `export`, `exam-verify`, `integrity-check`, `jobs status`) bazanı yalnız oxuma rejimində açır.
`export` yalnız öz audit sətrini yazır. `manage.py status` sonunda «grade ledger» sətri `ops.check`-in tapdığını göstərir:

| Kod | Mənası | Nə etməli |
|---|---|---|
| `key` | Açar yoxdur, başqaları oxuya bilir və ya `ZEKA_DATA`-dadır | `chmod 400`, qovluqdan kənara köçürün |
| `db_mode` | Baza faylı 0640-dan genişdir | `chmod 600 campus.db` |
| `sink_unset`, `audit_sink_unset` | Kənar qovluq təyin edilməyib | Yuxarıdakı addımlar |
| `sink_symlink`, `sink_inside_data`, `sink_missing`, `sink_open` (və `audit_sink_*`) | Qovluq uyğun deyil | Real qovluq, `ZEKA_DATA`-dan kənar, 0700 |
| `smtp` | E-poçt qurulmayıb | `ZEKA_SMTP_HOST` və s. |
| `jobs_off` | Prod-da `ZEKA_JOBS=0` | İşləri açın |
| `check_old`, `root_old` | 36 saatdır gecə yoxlaması və ya kök yoxdur | İşlərin icraçısına baxın (`manage.py jobs status`) |
| `undelivered` | 2 saatdan köhnə kök e-poçtla getməyib və ya kənar fayla yazılmayıb | SMTP və qovluğu düzəldin; növbəti `integrity.root` yenidən göndərir |

Hər problem administratorlara gündə bir dəfə bildirilir. Kök məktubu hər gün gəlir: gəlməyən gün alıcı üçün siqnaldır.

## Müdaxilə məşqi

Hər rübdə bir dəfə və hər buraxılışdan əvvəl, prod bazasının **nüsxəsində**, ayrıca maşında. Məqsəd: bazanı əlində tutan
şəxsin dəyişikliyinin tutulduğunu və komandanın nə edəcəyini bildiyini görmək. Aşağıdakı çıxışlar 2026-12-20-də demo
bazasının nüsxəsində alınıb (ELM-2190, bağlanmış cədvəl).

```bash
export ZEKA_DATA=/tmp/drill ZEKA_INTEGRITY_KEY_FILE=/tmp/drill-key/integrity.key   # nüsxə və açarın nüsxəsi
python backend/manage.py integrity-check                       # başlanğıc: CLEAN, çıxış 0
```

1. **Qoruyucu.** Bağlanmış xananı birbaşa dəyişməyə cəhd edin. Trigger rədd edir, heç nə yazılmır:

   ```bash
   sqlite3 $ZEKA_DATA/campus.db "UPDATE grades SET score=50 WHERE course_id=13 AND component='İmtahan' AND score=18"
   # xəta: statement_closed (trigger ABORT)
   ```

2. **Triggerlərin arxasında dəyişiklik.** Faylı tutan şəxs triggerləri silir, balı dəyişir, triggerləri eyni mətnlə qaytarır.
   Gecə yoxlaması sətri, son qanuni hadisəni və onun vaxtını göstərir (çıxış 1):

   ```bash
   sqlite3 $ZEKA_DATA/campus.db <<'SQL'
   BEGIN IMMEDIATE;
   -- grades cədvəlinin üç triggerinin mətnini .schema grades ilə saxlayın, sonra:
   DROP TRIGGER grades_locked_update; DROP TRIGGER grades_locked_delete; DROP TRIGGER grades_locked_insert;
   UPDATE grades SET score=50 WHERE course_id=13 AND component='İmtahan' AND score=18;
   -- saxlanmış CREATE TRIGGER mətnləri burada
   COMMIT;
   SQL
   python backend/manage.py integrity-check
   #   state      findings       1
   #       problem=differs table=grades user_id=30 course_id=13 component=İmtahan event_seq=253 ...
   ```

3. **Dəftərin də yenidən yazılması.** Eyni şəxs hadisənin `new` sahəsini dəyişdirilmiş bala uyğunlaşdırır. Açarsız MAC tutmur:

   ```bash
   #   chain      findings       1
   #       problem=mac seq=253
   ```

   Açarla birlikdə zənciri bütöv yenidən yazan şəxsi `roots` bəndi tutur: e-poçtla və kənar qovluqla getmiş köklər yeni
   zəncirdə yoxdur (`anchor_differs`). Buna görə açar, baza və kənar qovluq ayrı adamlarda olmalıdır.

4. **Cavab (məşqdə səsli danışılır).** Xəbərdarlıq kimə gəldi (`check_state`, `check_chain`: tədris hissəsi, rəhbərlik,
   təhlükəsizlik əlaqəsi; administratora yox)? Kim nüsxəni götürür, kim `docs/runbooks/incident.md`-ni aparır, hansı backup
   son təmiz nüsxədir (`integrity-check --backup`)? Qanuni dəyər dəftərin hadisəsidir (`event_seq`): bərpa backupdan və ya
   düzəliş axını ilə, heç vaxt əl ilə SQL ilə.
5. Məşqin nüsxəsini və müvəqqəti açar nüsxəsini silin; nəticəni `docs/runbooks/restore-log.md`-yə tarix və iştirakçılarla yazın.

## Açarın dəyişdirilməsi (rotasiya)

İldə bir dəfə, açarı bilən şəxs işdən ayrılanda və ya açar faylının sızdığı şübhəsində:

1. `echo "k2:$(openssl rand -hex 32)" >> infra/secrets/integrity.key` (köhnə sətri silməyin; fayl 0400 qalır).
2. Tətbiqi yenidən başladın. Yeni hadisələr `k2` ilə imzalanır, köhnələr `k1` ilə yoxlanır.
3. `python backend/manage.py integrity-check` təmizdir; yeni açarın kağız və ya şifrəli nüsxəsi seyfə qoyulur.
4. Sızma şübhəsində: həmin gündən əvvəlki köklər kənarda olduğu üçün köhnə hadisələr hələ də sübutdur; sızmadan sonrakı
   müddətin hadisələrini `roots` bəndi ilə gündəlik köklərə qarşı yoxlayın.
   Köhnə açar bazanın nüsxəsi ilə birlikdə ikinci faktorun açarlarını da açır: əməkdaşların ikinci faktorunu sıfırlayın, onlar
   yenidən qoşsun (yeni açarla şifrələnir). Sızmadan sonra verilmiş sənədləri reyestrdəki müraciətlərlə tutuşdurun.
