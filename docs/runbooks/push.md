# Runbook: push bildirişləri (Web Push)

Kod: `backend/zeka/core/webpush.py` (kripto: P-256, RFC 8291 `aes128gcm`, RFC 8292 VAPID; təmiz Python, I/O yoxdur),
`backend/zeka/modules/comms/` (abunə, növbə, job `push.send`, açar), `frontend/sw.js` (service worker), `frontend/js/push.js`
(profil → «Bildirişlər»). Testlər: `tests/unit/test_webpush.py` (dərc olunmuş vektorlar), `tests/integration/test_push_*.py`,
`tests/e2e/push.js` (brauzerdə push, CDP ilə). Task 50, CW-01…CW-06.

## Necə işləyir

1. İstifadəçi profildə «Bu cihazda bildirişləri aç» düyməsini basır. Brauzer icazə soruşur (yalnız düymə ilə, heç vaxt
   özbaşına), push xidmətindən ünvan alır və onu `POST /api/push/subscribe` ilə portala verir.
2. `store.notify` hər bildirişi portalda yazır; istifadəçinin abunəsi varsa və həmin növ açıqdırsa, eyni əməliyyatda
   `push_outbox` sətri yaranır (hər abunəyə bir).
3. Job `push.send` (30 saniyədə bir, `manage.py jobs status`) növbədəki sətirləri şifrələyir, VAPID ilə imzalayır və push
   xidmətinə göndərir: bir icrada ən çox 200 sətir, 8 axın, 20 saniyə. Yazı əməliyyatı açıq ikən şəbəkəyə çıxılmır.
4. Brauzer bildirişi göstərir; klik portalın həmin səhifəsini açır.

Bildirişdə yalnız başlıq (fənn, tapşırıq adı, son tarix) və portal daxilindəki keçid olur. Bal, rəy, şərh mətni, fayl
adı, başqa tələbənin adı heç vaxt push-a düşmür: kilid ekranını hamı görə bilər. Mətn alıcının dilindədir.

Gözləmə qaydaları: sakit saatlarda (susmaya görə 22:00–08:00, istifadəçi dəyişir) push saxlanır və sakit saat bitəndə
gedir; tələbənin açıq imtahan cəhdi varsa push imtahan bitənə qədər saxlanır; 24 saatdan (və ya bildirişin öz
müddətindən, məsələn, son tarixdən) köhnə push atılır.

## Çıxış hostları (firewall)

Prod serverdən 443-cü porta birbaşa HTTPS çıxışı lazımdır (yalnız bu domenlərə; job HTTP proksisindən keçmir, SMTP
kimi):

| Brauzer | Host |
|---|---|
| Chrome, Edge (Android, masaüstü), Opera | `fcm.googleapis.com` |
| Firefox | `*.push.services.mozilla.com` (adətən `updates.push.services.mozilla.com`) |
| Safari (macOS, iOS 16.4+) | `*.push.apple.com` (məsələn, `web.push.apple.com`) |
| Köhnə Edge, Windows | `*.notify.windows.com` |

Abunə yalnız bu hostlara qəbul olunur (`comms/domain.endpoint_host`): `https`, port yoxdur və ya 443, IP, IDN və başqa
domen rədd edilir. Prod-da göndərişdən əvvəl hostun ünvanı yoxlanır: şəxsi və ya daxili ünvana gedilmir. Yönləndirmə
izlənmir, cavabdan ən çox 4 KB oxunur, TLS sertifikatı və host adı yoxlanır.

## VAPID açarı

- Fayl: `data/vapid.json` (`ZEKA_DATA` qovluğunda), ilk startda yaranır (`store.init`, `--workers`-də fork-dan əvvəl).
  İcazə 0600, qovluq 0700. Açar bazada, ayarlarda, loqda, admin səhifəsində, ixracda və `manage.py` çıxışında yoxdur.
- `ZEKA_VAPID_PRIVATE` (32 baytlıq gizli açar, base64url) fayldan üstündür: bir neçə serverdə eyni açar lazımdırsa və ya
  açar gizli saxlancdan gəlirsə.
- Açarın SHA-256 izi bazada (`settings.push_key`) saxlanır. Start zamanı iz fərqlidirsə bütün abunələr silinir: köhnə
  açarla edilmiş abunələr yeni açarla işləməz. Brauzer növbəti açılışda açarı müqayisə edib özü yenidən abunə olur.
- Açar oxunmursa (fayl pozulub, icazə yoxdur) portal işləyir, push sönülüdür, `ops.check` administratora xəbər verir
  («Push bildirişlərinin açarı oxunmur»). Pozuq fayl heç vaxt avtomatik əvəz olunmur: əvvəl səbəbi araşdırın.

```bash
python backend/manage.py push-key                # mənbə (file/env), izin ilk 16 simvolu, abunə sayı
python backend/manage.py push-key --rotate       # yeni açar: bütün abunələr silinir, auditdə «push_key_changed»
```

Açarı dəyişin: açar sızıbsa (sahibi bütün abunəçilərə saxta bildiriş göndərə bilər), serverə icazəsiz giriş olubsa və
ya fayl itibsə. Dəyişdikdən sonra istifadəçilər portalı növbəti açanda bildirişlər özü bərpa olur; heç kimin icazəni
yenidən verməsi lazım deyil.

Backup: `data/vapid.json` hər şifrəli dəstdədir (`manage.py backup`, manifestin `files` sahəsi) və bərpa onu 0600 ilə
yazır. Açarsız bərpa da işləyir: yeni açar yaranır və abunələr silinir.

## Yoxlama

```bash
python backend/manage.py push-test --user USERNAME
```

Hesabın hər abunəsinə sabit mətn («Zəka: sınaq bildirişi») göndərir, auditə yazır və nəticəni çap edir
(`sent 1 · ...`). Abunə yoxdursa kod 1: istifadəçi həmin cihazda «Profil → Bildirişlər → Bu cihazda bildirişləri aç»
etməlidir. Real cihazlarla yoxlama (CI bunu sübut edə bilmir): Android Chrome, masaüstü Firefox və Edge, iOS 16.4+.

Admin: `GET /api/admin/push` (açar vəziyyəti, abunə sayı, son sutkanın sayları), `PUT /api/admin/push {"enabled": false}`
kanalı yenidən yerləşdirmədən söndürür (auditdə): abunə 503 verir, job heç nə göndərmir, portal bildirişləri davam edir.

Sinif işlərinin faylları (SA-60): `GET /api/admin/classwork`, `PUT /api/admin/classwork {"uploads": false}` tələbə və müəllim
yükləməsini bütün işçilərdə dərhal dayandırır (auditdə `classwork_uploads_off`): `POST /api/classwork/files` sorğunun gövdəsini
oxumadan 503 qaytarır; artıq yüklənmiş faylların endirilməsi və mətnlə təhvil davam edir. Hadisə bitəndə `{"uploads": true}`.

## Xəbərdarlıqlar (`ops.check`)

| İşarə | Mənası | Nə etməli |
|---|---|---|
| `push:key` | Açar oxunmur, push sönülüdür | `data/vapid.json`-un icazəsini və məzmununu yoxlayın; lazımsa `push-key --rotate` |
| `push:rejected` | Push xidmətləri son sutkada sorğularımızı rədd edib (400, 401, 403, 413) | `manage.py jobs status`; `push_outbox.last_status`; VAPID `sub` (`ZEKA_SECURITY_CONTACT`) və saat |

404/410 cavabı xəta deyil: brauzer abunəni ləğv edib, sətir və abunə silinir. 429 və 5xx sətri gözlədir (`Retry-After`
və ya 1, 2, 4… dəqiqə), 24 saatdan sonra atılır.

## iOS

Safari-də push yalnız iOS/iPadOS 16.4+ və portal «Ana ekrana əlavə et» ilə quraşdırıldıqda işləyir. Profil səhifəsi
iOS-da quraşdırılmamış portalda düyməni deyil, təlimatı göstərir. Bunu real cihazda yoxlayın.

## Məxfilik və saxlama

- `push_subscriptions`: brauzerin ünvanı və açarları, cihazın adı, tarixlər. Silinir: çıxışda (həmin sessiyanın abunəsi),
  parol dəyişəndə və ya sıfırlananda, «bütün cihazlardan çıx»da, hesab söndürüləndə, şəxsin silinməsində, başqa şəxs eyni
  brauzerdə daxil olanda. İxracda yalnız xidmət, cihaz və tarixlər (`identity/privacy.OMIT`).
- `push_outbox`: mətn yalnız göndərilənə qədər; göndəriləndə, atılanda və rədd olunanda boşaldılır; sətir 30 gün sonra
  silinir (`retention.purge`). `docs/privacy/data-inventory.md`.
- Açıq demoda (`ZEKA_ALLOW_OPEN_DEMO=1`) abunə bağlıdır: demo hesabı hamı üçün ortaqdır. Giriş kodlu demoda profil
  səhifəsi bunu xəbərdar edir. `run.py --reset` bazanı silir, abunələr də gedir.
- Serverin diskinə çıxışı olan şəxs `data/` qovluğunu oxuya bilər: disk şifrələməsi və `data/`-ya kimin girdiyi
  `deploy.md`-dədir. Bazanı oxuyan VAPID açarı olmadan push göndərə bilmir (açar bazada deyil).

## Qalan risk

- Təmiz Python P-256 sabit-vaxtlı deyil: yalnız hər mesajın efemer açarı və VAPID imzası üçün işlədilir; imza host
  başına 12 saatda bir yaranır, kənardan ölçülə bilməz.
- Sessiyası bitmiş, amma çıxış edilməmiş ortaq cihaza push getməyə davam edir (yükdə şəxsi məzmun yoxdur).
- Real push xidmətləri CI-dan əlçatan deyil: şifrələmə, VAPID və service worker testlə, çatdırılma real cihazda
  yoxlanır.
