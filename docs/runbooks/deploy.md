# Runbook: yerləşdirmə (Docker, Caddy)

Fayllar: `infra/Dockerfile`, `infra/compose.yml`, `infra/Caddyfile`, `infra/.env.example`. Demo üçün ayrıca
`infra/compose.demo.yml` var: o, parolsuz demo girişi ilə yalnız bu kompüterdə açılır.

## Quruluş

```
internet ──443/80──▶ caddy (TLS, HSTS tətbiqdən, sorğu ≤ 16 MB) ──daxili şəbəkə──▶ app:5070 (ZEKA_MODE=prod)
                                                                              │
                         həcmlər: zeka-data (baza, yükləmələr), zeka-backups, zeka-logs, caddy-data (sertifikatlar), caddy-config
```

- `app` servisinin `ports:` bəndi yoxdur. Onu yalnız Caddy görür.
- `app` konteyneri `zeka` istifadəçisi (uid 10001) ilə işləyir. Kök fayl sistemi yalnız oxunandır (`read_only`), bütün
  Linux imkanları götürülüb (`cap_drop: ALL`), `no-new-privileges` aktivdir. Kod root-a məxsusdur və tətbiq onu dəyişə bilmir.
- Hər servisin Docker jurnalı 50 MB × 5 faylla məhdudlaşır.
- Saat qurşağı: `TZ=Asia/Baku` (Dockerfile) və `ZEKA_TZ` (tətbiq).

## İlk quraşdırma

```bash
timedatectl show -p NTPSynchronized --value                    # yes: sənədlərin, son tarixlərin və imtahanın vaxtı host saatındandır
git clone <repo> /opt/zeka && cd /opt/zeka
cp infra/.env.example infra/.env && chmod 600 infra/.env        # dəyərləri doldurun (aşağıdakı cədvəl)
mkdir -p infra/secrets/ssh
(umask 077; openssl rand -base64 48 > infra/secrets/backup.key)   # açarın kağız nüsxəsi seyfə: docs/runbooks/backup.md
(umask 277; echo "k1:$(openssl rand -hex 32)" > infra/secrets/integrity.key)   # qiymət dəftərinin açarı: nüsxəsi seyfə, backupa girmir
install -d -m 700 -o 10001 -g 10001 /srv/zeka-roots /srv/zeka-audit              # dəftərin kökləri və auditin nüsxəsi (runbooks/integrity.md)
chown -R 10001:10001 infra/secrets && chmod 700 infra/secrets/ssh
docker compose -f infra/compose.yml up -d --build
docker compose -f infra/compose.yml exec app python backend/manage.py create-admin --username <ad> --name "<Ad Soyad>"
```

Bilik bazası: yeni bazada kampus köməkçisinin nümunə məqalələri qaralamadır (`content/campus_kb.md`, mənbəyi «(demo)» yazılıb).
Tədris hissəsi «Bilik bazası» bölməsində (`/admin/kb`) hər məqaləni universitetin öz qaydası ilə yoxlayır, mətnini və mənbəyini
düzəldir, sonra dərc edir. Dərc olunmayan məqalədən cavab verilmir: köməkçi sualı dəstəyə yönəldir.
Əvvəlki versiyada yaradılmış bazada bu nümunələr yeni versiyanın ilk başlanğıcında qaralamaya çevrilir; bir dəfə də olsa
«Bilik bazası»nda saxlanmış məqalə olduğu kimi qalır.

Ssh ilə backup üçün `infra/secrets/ssh/`-ə `id_ed25519` (600) və `known_hosts` qoyulur (sahibi 10001). Bu açarlar və backup açarı yalnız `backup` servisinə qoşulur (`docker compose run --rm backup`), veb konteyneri onları görmür.

## `.env` dəyişənləri

| Dəyişən | Nümunə | Mənası |
|---|---|---|
| `SITE_ADDRESS` | `zeka.aztu.edu.az` | Caddy-nin xidmət etdiyi host adı. DNS bu serverə yönəlməlidir, 80 və 443 portları açıq olmalıdır. Caddy sertifikatı özü alır və yeniləyir. Boş olarsa `compose` başlamır |
| `PUBLIC_URL` | `https://zeka.aztu.edu.az` | Portalın ictimai ünvanı: sənədlərin QR kodları bura yönəlir, cookie-lər `Secure` olur, tətbiq HSTS göndərir. `SITE_ADDRESS` ilə eyni host olmalıdır |
| `ZEKA_MODE` | `prod` | Prod rejimi: demo girişi və demo marşrutları yoxdur, insanlar toxum kimi yaradılmır, baza heç vaxt silinmir, `--reset` qadağandır |
| `ZEKA_PROXY_HOPS` | `1` | Tətbiqin qabağındakı etibarlı proksilərin sayı. Caddy birdir. Müştəri ünvanı `X-Forwarded-For`-un sağdan 1-ci elementindən götürülür |
| `ZEKA_TZ` | `Asia/Baku` | Universitetin saat qurşağı: dərs cədvəli, son tarixlər və jurnal vaxtları. Tanınmayan qurşaqla server (prod da, demo da) başlamır. tz bazası olmayan Windows-da `Asia/Baku` və `UTC` işləyir (`clock.BAKU`: UTC+04:00, 1996–2015-in yayında tz bazası kimi UTC+05:00; 1993-dən əvvəlki anlar yoxdur); başqa qurşaq üçün `pip install tzdata` |
| `ZEKA_WORKERS` | `2` | Eyni portu paylaşan proseslər. Nüvə sayından çox olmasın. İndeks bir dəfə qurulur və proseslər onu paylaşır (`docs/perf/baseline.md`) |
| `BACKUP_REMOTE` | `zeka-backup@backup.aztu.edu.az:/srv/zeka-backups` | Ölkə daxilində ikinci host (ssh) və ya qoşulmuş qovluq. Prod-da boş olarsa `infra/backup.sh` 4 kodu ilə bitir |
| `BACKUP_KEY_FILE` | `/run/secrets/backup_key` | Backup açarı. `compose` onu `infra/secrets/backup.key`-dən sirr kimi qoşur. Dəyəri dəyişməyin |
| `ZEKA_INTEGRITY_SINK`, `ZEKA_AUDIT_SINK` | `/var/lib/zeka/roots`, `/var/lib/zeka/audit` | Dəftərin gündəlik kökləri (`roots.jsonl`) və auditin kənar nüsxəsi (`audit.jsonl`): hostun `/srv/zeka-roots` və `/srv/zeka-audit` qovluqları, data həcmindən kənar, mümkünsə başqa disk və ya host, fayllarda `chattr +a`. Olmasa `status` və saatlıq `ops.check` bunu yazır (`docs/runbooks/integrity.md`) |
| `ZEKA_INTEGRITY_KEY_FILE` | `/run/secrets/integrity_key` | Qiymət dəftərinin (`grade_events`) HMAC açarı. `compose` onu `infra/secrets/integrity.key`-dən sirr kimi qoşur. Fayl `kid:hex` sətirləridir (sonuncu imzalayır, əvvəlkilər yoxlayır), hər açar ən azı 32 təsadüfi bayt, sahibi 10001, rejimi 400 və ya 600, data qovluğundan kənarda. Açarsız, zəif açarla, demo açarı ilə və ya açar data qovluğunda olanda prod başlamır. Açarın nüsxəsi seyfdə saxlanır: o itsə dəftəri yoxlamaq olmur |
| `ZEKA_INTEGRITY_SINK` | boş | İstəyə görə: data qovluğundan kənar (başqa disk və ya host, yalnız əlavə rejimi) qovluq. Dəftərin kökləri onun `roots.jsonl` faylına sətir-sətir əlavə olunur |
| `AZTU_LLM_PROVIDER` | boş | İstəyə görə xarici LLM: `openai`, `azure` və ya `anthropic`. Boş olarsa oflayn mühərrik cavab verir |
| `AZTU_LLM_BASE_URL` | boş | OpenAI-uyğun və ya Azure son nöqtəsi |
| `AZTU_LLM_API_KEY` | boş | LLM açarı. Yalnız `infra/.env`-də saxlanır, o da git-ə düşmür |
| `AZTU_LLM_MODEL` | boş | Modelin adı |
| `AZTU_LLM_VENDOR` | boş | Xidməti göstərən təşkilat (məsələn, "OpenAI, L.L.C."). Məxfilik bildirişində göstərilir. Xarici LLM qoşulubsa doldurulmalıdır: bu və ölkə boş olanda xarici AI işlənmir, suala oflayn mühərrik cavab verir |
| `AZTU_LLM_COUNTRY` | boş | Xidmətin məlumatı emal etdiyi ölkə. Bildirişdə göstərilir; bu iki dəyər dəyişəndə xarici AI razılığı yenidən soruşulur (`docs/privacy/data-inventory.md`, "Qərarlar") |
| `ZEKA_SMTP_HOST` | `smtp.aztu.edu.az` | E-poçt releyi (Task 36). Boş olarsa e-poçt növbəyə yazılmır, bildirişlər yalnız portalda görünür |
| `ZEKA_SMTP_PORT` | `587` | Relenin portu. `ssl` ilə adətən `465` |
| `ZEKA_SMTP_TLS` | `starttls` | `starttls`, `ssl` və ya `none`. `none` yalnız bu maşındakı relə (127.0.0.1) üçün: parol şəbəkədən açıq getmir |
| `ZEKA_SMTP_USER` | `zeka@aztu.edu.az` | İstəyə görə relə girişi |
| `ZEKA_SMTP_PASSWORD` | boş | Relenin parolu. Yalnız `infra/.env`-də saxlanır, git-ə düşmür |
| `ZEKA_SMTP_FROM` | `zeka@aztu.edu.az` | Göndərənin ünvanı |
| `ZEKA_SECURITY_CONTACT` | `mailto:security@aztu.edu.az` | Zəifliyi bildirmə ünvanı, `/.well-known/security.txt`-də göstərilir (Task 41). `mailto:` və ya `https:` ilə başlayır. Boş olarsa fayl yoxdur |
| `ZEKA_VAPID_PRIVATE` | boş | Push bildirişlərinin VAPID gizli açarı (base64url, 32 bayt; Task 50). Boş olarsa açar ilk startda `data/vapid.json`-da (0600) yaranır və backup-a düşür. Açar dəyişəndə bütün abunələr silinir, brauzerlər yenidən abunə olur. Qaydalar və çıxış hostları: `docs/runbooks/push.md`. `ZEKA_SECURITY_CONTACT` push xidmətlərinə əlaqə ünvanı kimi də gedir |
| `ZEKA_SECURITY_EXPIRES` | `2027-05-01` | Ünvanın yenidən yoxlanacağı tarix (İİİİ-AA-GG, ən çox bir il sonra): faylın `Expires` sahəsi. Boş, keçmiş və ya bir ildən uzaq olarsa fayl yoxdur. Tarixdən əvvəl ünvanı yoxlayın və tarixi yeniləyin |
| `ZEKA_ALERT_BACKUP_HOURS` | `26` | Ən yeni backup bu qədər saatdan köhnədirsə, administratorlara xəbərdarlıq göndərilir. Saatlıq backup ilə `2` (`docs/runbooks/backup.md`, «Xəbərdarlıqlar») |
| `ZEKA_ALERT_DISK_PCT` | `20` | Məlumat və ya backup diskində boş yer bu faizdən azdırsa, xəbərdarlıq göndərilir |
| `ZEKA_ALERT_JOB_FAILS` | `3` | Dövri iş ardıcıl bu qədər dəfə uğursuz olarsa, xəbərdarlıq göndərilir |
| `ZEKA_ALERT_LEASE_MINUTES` | `10` | İş icraçısının icarəsi bu qədər dəqiqədən çox əvvəl bitibsə, icraçı işləmir sayılır |

`ZEKA_ACCESS_CODE` və `ZEKA_ALLOW_OPEN_DEMO` yalnız demo üçündür: prod-da istifadə olunmur.

E-poçt `outbox` cədvəli ilə gedir: hər dəqiqə `outbox.send` işi vaxtı çatan məktubları alıcının dilində göndərir. Relə əlçatmazdırsa məktub itmir, 1, 2, 4 ... dəqiqədən sonra (ən çox 6 saat) yenidən cəhd olunur; 8 cəhddən sonra `failed` qalır. Vəziyyət: `python backend/manage.py jobs status` və `SELECT status, COUNT(*) FROM outbox GROUP BY status`.

Semestr cədvəlinin hesablamaları və dərci (Task 48) `timetable.work` işi ilə, hər 30 saniyədə bir hissə gedir. `--workers N` ilə iş icraçısı ayrıca prosesdir və həlledici sorğulara mane olmur; tək prosesdə o, sorğularla eyni prosessor nüvəsini bölüşür, ona görə prod-da `--workers 2` və ya daha çox işlədin. Vəziyyət: `SELECT id, kind, status, progress, error FROM tt_runs WHERE status IN ('queued','running')`.

## TLS

- Susmaya görə Caddy sertifikatı ACME (Let's Encrypt) ilə alır. Bunun üçün 80 və 443 portları internetdən açıq olmalıdır.
- Universitetin öz sertifikatı ilə: `infra/Caddyfile`-da `reverse_proxy` sətrindən əvvəl
  `tls /etc/caddy/certs/fullchain.pem /etc/caddy/certs/privkey.pem` əlavə edin. Fayllar `caddy` servisinə yalnız
  oxunan həcm kimi qoşulur (`./secrets/certs:/etc/caddy/certs:ro`).
- HSTS-i tətbiq göndərir (`PUBLIC_URL` `https://` ilə başlayanda). CSP və `nosniff` də tətbiqdən gəlir.

## Proksi zənciri

Caddy-də `trusted_proxies` təyin olunmayıb. Buna görə müştərinin göndərdiyi `X-Forwarded-For` atılır və yerinə müştərinin
real ünvanı yazılır. Tətbiq `ZEKA_PROXY_HOPS=1` ilə bu ünvanı götürür.

Caddy-nin qabağına ikinci proksi (yük balanslaşdırıcı, WAF) qoyulsa, iki şey **birlikdə** dəyişir:
1. `infra/Caddyfile`-da qlobal blok: `servers { trusted_proxies static <proksinin ünvanı> }`;
2. `infra/.env`-də `ZEKA_PROXY_HOPS=2`.

Yalnız birini dəyişmək ya müştəri ünvanını proksinin ünvanı edir (limitlər hamını birlikdə sayır), ya da saxta
`X-Forwarded-For`-a yol açır.

## Yeniləmə

Açıq imtahan olmayan vaxtda, dərs saatlarından kənar.

```bash
cd /opt/zeka && docker compose -f infra/compose.yml run --rm -T backup     # kod 0
git rev-parse HEAD > /opt/zeka-previous                                      # geri qaytarma üçün
git fetch --tags && git checkout <yeni teq> && docker compose -f infra/compose.yml up -d --build
```

Yeni miqrasiyalar başlanğıcda tətbiq olunur. Bundan əvvəl bazanın nüsxəsi `zeka-data` həcmindəki `backups/`-a yazılır.
Baza koddan yenidirsə, tətbiq başlamır.

## Geri qaytarma

Yeni versiya işləmirsə (başlamır, `/healthz` 200 vermir, əsas səhifə xəta verir):

1. Yeni versiya miqrasiya **tətbiq etməyibsə** (`manage.py status` əvvəlki kimidir): köhnə koda qayıtmaq kifayətdir.
   ```bash
   git checkout $(cat /opt/zeka-previous) && docker compose -f infra/compose.yml up -d --build
   ```
2. Miqrasiya **tətbiq olunubsa**, köhnə kod yeni bazanı açmır ("baza koddan yenidir"). Yeniləmədən əvvəlki backup-dan
   bərpa edin (`docs/runbooks/backup.md`, Bərpa), sonra 1-ci addım. Yeniləmədən sonra yazılanlar itir: bərpadan əvvəl
   `manage.py export --kind grades|attendance|status-changes --since <yeniləmə anı>` ilə saxlayın və bərpadan sonra
   dekanlıqla yenidən daxil edin.
3. Səbəb `docs/runbooks/incident.md` ilə qeydə alınır.

## Kənar izləmə (sahibin əməliyyat addımı)

Tətbiq öz dayanmasını özü bildirə bilmir: server, Docker və ya şəbəkə dayananda daxili xəbərdarlıqlar
(`docs/runbooks/backup.md`, «Xəbərdarlıqlar») və e-poçt növbəsi də dayanır. Buna görə serverdən kənarda işləyən istənilən
HTTP monitoru qurulur. Bu, sahibin və ya AzTU İT-in addımıdır, kodda dəyişiklik tələb etmir:

| Parametr | Dəyər |
|---|---|
| Ünvan | `https://<SITE_ADDRESS>/healthz` |
| Üsul və aralıq | `GET`, hər dəqiqə, cavab gözləmə müddəti 10 saniyə |
| Uğurlu cavab | HTTP 200 (tətbiq cavab vermirsə, Caddy 502 qaytarır) |
| Xəbərdarlıq | Ardıcıl 2 uğursuz yoxlamadan sonra (təxminən 2 dəqiqə), növbətçi adminə və sahibə e-poçt və ya SMS |
| Bərpa bildirişi | Açıq; kəsilmənin müddəti insident jurnalına yazılır (`docs/runbooks/incident.md`) |
| TLS | Sertifikatın bitməsinə 14 gün qalanda xəbərdarlıq (monitor bunu dəstəkləyirsə) |

Monitor ikinci hostda (backup hostu) `cron` + `curl` ilə də qurula bilər: `curl -fsS -m 10 https://<ad>/healthz` iki
dəfə ardıcıl alınmazsa, `mail` göndərilir. Hazır xidmət (UptimeRobot, Better Stack, Zabbix, Uptime Kuma və s.) seçimi
sahibindir. `/healthz` yalnız bazanın cavab verdiyini, prosesi və saatı göstərir: backup, disk və iş icraçısının
vəziyyəti orada yoxdur (onlar admin səhifəsində və `manage.py jobs check`-dədir). Qurulandan sonra bir dəfə sınanır:
`docker compose -f infra/compose.yml stop app`, 2–3 dəqiqə ərzində xəbərdarlıq gəlməlidir, sonra `start app`.

## Yoxlama

```bash
C="docker compose -f infra/compose.yml"
curl -sk -D- https://localhost/healthz                         # 200, strict-transport-security, content-security-policy, nosniff
$C exec app id -u                                              # 10001
docker inspect -f '{{.Name}} {{.HostConfig.LogConfig.Config}}' $($C ps -q)   # max-file:5 max-size:50m
$C exec app python -c "import time; print(time.strftime('%z'))"   # +0400
timedatectl show -p NTPSynchronized --value                    # yes
curl -sk -H 'X-Forwarded-For: 1.2.3.4' https://localhost/healthz; $C logs app | grep -c '1.2.3.4'   # 0
$C exec caddy hostname -i                                      # jurnaldakı "ip" bu ünvan deyil
curl -s -m 3 http://localhost:5070/healthz                     # qoşulmur: tətbiqin portu hostda açıq deyil
$C restart && $C exec app python backend/manage.py status      # məlumat yerindədir
```

Bu yoxlamalar 2026-11-18-də `SITE_ADDRESS=localhost` ilə aparılıb və hamısı keçib. İstisna: sınaq mühitinin şəbəkəsi
Debian paket serverini bağladığı üçün `openssh-client` paketi qurulmayan image ilə işlənib. `tzdata` və `openssl` baza
image-də artıq var. Ssh ilə göndərmə `tests/migration/test_backup_restore.py`-də saxta ssh ilə yoxlanır.
