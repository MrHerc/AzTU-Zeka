# Windows kompüterində müvəqqəti server (demo, Cloudflare Tunnel)

Bu, sınaq və təqdimat üçündür. Real istifadə üçün `deploy.md` (prod) lazımdır.

Kompüter 24 saat açıq və internetə qoşulu qalmalıdır. Server yalnız `127.0.0.1`-də dinləyir: susmaya görə 5070 portunda, başqa port üçün `-Port N` yazın. Ziyarətçini domenə `cloudflared` gətirir:
- routerdə port açılmır;
- ev IP-niz görünmür;
- TLS sertifikatını Cloudflare verir.

## 1. Proqramlar (bir dəfə)

PowerShell-də:

```powershell
winget install -e --id Python.Python.3.13
winget install -e --id Git.Git
winget install -e --id Cloudflare.cloudflared
```

Sonra PowerShell-i bağlayıb yenidən açın.

## 2. Kod

```powershell
git clone https://github.com/MrHerc/AzTU-Zeka C:\Zeka
```

## 3. Tunnel (Cloudflare panelində)

1. **Zero Trust → Networks → Tunnels → Create a tunnel**. Növü **Cloudflared**, adı `zeka`.
2. **Windows** seçin.
3. Göstərilən `cloudflared.exe service install <token>` əmrini kopyalayın. Onu **administrator** PowerShell-də işlədin.
   - Token sirdir: heç kimə göndərməyin, heç yerə yazmayın.
4. **Public Hostname** bölməsinə domeninizi və ya alt domeni yazın, məs. `zeka.example.az`.
   - Service: **HTTP**.
   - URL: `127.0.0.1:5070` (başqa port seçmisinizsə, o port).
   - Yadda saxlayın.

## 4. Serveri quraşdırmaq

**Administrator** PowerShell-də:

```powershell
cd C:\Zeka
powershell -ExecutionPolicy Bypass -File infra\windows\zeka-server.ps1 -Domain zeka.example.az -Install
```

Başqa port üçün `-Port 3500` əlavə edin. Eyni əmri təkrar işlətmək olar: köhnə serveri dayandırıb yenisini qurur.

Skript bunları edir:
- `Zeka` adlı tapşırıq yaradır və tapşırıq hər açılışda başlayır, istifadəçi daxil olmasa da;
- server düşəndə onu 1 dəqiqə sonra yenidən başladır;
- elektrik şəbəkəsində kompüterin yatmasını söndürür.

Port başqa proqramdadırsa, server onu bölüşmür: `data\server.err`-ə yazır və hər dəqiqə yenidən yoxlayır.

**Noutbuk.** Qapaq bağlananda Windows adətən yuxuya gedir və sayt dayanır. Şəbəkəyə qoşulu olanda bunu söndürmək üçün (administrator PowerShell):

```powershell
powercfg /setacvalueindex scheme_current sub_buttons lidaction 0
powercfg /setactive scheme_current
```

Batareyada işləyəndə yuxu ayarı dəyişmir.

Giriş kodu ilk başlanğıcda yaranır və heç yerə göndərilmir. Onu belə görmək olar:

```powershell
type C:\Zeka\data\access-code.txt
```

Yoxlamaq üçün `https://zeka.example.az` ünvanını açın. Demo girişi bu kodu istəyəcək.

## 5. Gündəlik işlər

| İş | Əmr |
|---|---|
| Jurnal | `Get-Content C:\Zeka\data\server.log -Tail 50` |
| Yeniləmə | Özü yenilənir: dəqiqədə bir `main`-i yoxlayır. Yeni commit gələndə (yalnız fast-forward) serveri yenidən başladır, düşən serveri də yenidən başladır. `main`-ə push edən portalı bu kompüterdə yeniləyir, Render-də olduğu kimi |
| Yeniləmənin xətası | `type C:\Zeka\data\update.err` (boşdursa, qaydasındadır) |
| Dayandırmaq | `powershell -ExecutionPolicy Bypass -File C:\Zeka\infra\windows\zeka-server.ps1 -Stop`. `Stop-ScheduledTask Zeka` tək başına yalnız nəzarətçini dayandırır, server işləyir |
| Yenidən başlatmaq | `Start-ScheduledTask Zeka` |
| Silmək | Əvvəl `-Stop`, sonra `Unregister-ScheduledTask Zeka` |
| Kodu dəyişmək | `-Stop`, `data\access-code.txt`-i silin, `Start-ScheduledTask Zeka`: yeni kod yaranır |

Məlumat `C:\Zeka\data`-dadır və restartda itmir. Ehtiyat nüsxə üçün serveri `-Stop` ilə dayandırın, sonra bu qovluğu kopyalayın.

## Məhdudiyyətlər

- Repo private olsa, yeniləmə dayanır: tapşırıq GitHub-a daxil ola bilmir. Onda klona yalnız oxuma hüquqlu deploy key lazımdır.
- Windows-da bir proses işləyir (`--workers` yalnız Linux və macOS-dadır). Təxminən 270 sorğu/san çəkir, demo üçün yetir.
- Kompüter və ya internet kəsiləndə sayt da açılmır.
- Bu, demo rejimidir: parolsuz giriş, yalnız ortaq kodla qorunur. Real istifadəçilər və məlumat üçün `ZEKA_MODE=prod` lazımdır (`deploy.md`).

Bu addımlar `tests/windows/server_smoke.ps1` ilə GitHub-un Windows maşınında yoxlanır (`.github/workflows/windows-server.yml`).
