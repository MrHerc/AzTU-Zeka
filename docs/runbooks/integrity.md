# Runbook: qiymət dəftəri və rolların ayrılması (Task 49)

Kod: `backend/zeka/core/ledger.py` (açar, MAC), `backend/zeka/modules/journal/service.py` (`_events`, `ensure_baseline`),
`backend/zeka/modules/integrity/` (xəbərdarlıqlar, köklər). Miqrasiyalar: `0490` (dəftər, köklər), `0493` (audit konteksti,
xəbərdarlıqlar), `0495` (step-up), `0496` (qrantların əhatəsi, admin rolunun ayrılması). Testlər: `tests/unit/test_ledger.py`,
`tests/integration/test_grade_ledger.py`, `tests/security/test_grade_integrity.py`.

Bu sənədi dəst B5 tamamlayır (gecə yoxlaması, kənar kökün göndərilməsi, müdaxilə məşqi). Burada B1-in hissəsidir.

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
- Açar backupa girmir (data qovluğundan kənardadır). Kağız və ya şifrəli nüsxəsi seyfdə saxlanır: açar itsə dəftəri
  yoxlamaq olmur, yeni yazılar isə yeni açarla davam edə bilər.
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
