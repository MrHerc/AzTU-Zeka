# Windows kompüterində müvəqqəti server (demo, Cloudflare Tunnel)

Bu, sınaq və təqdimat üçündür. Real istifadə üçün `deploy.md` (prod) lazımdır.

Kompüter 24 saat açıq və internetə qoşulu qalmalıdır. Server yalnız `127.0.0.1:5070`-da dinləyir. Ziyarətçini domenə `cloudflared` gətirir:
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
   - URL: `localhost:5070`.
   - Yadda saxlayın.

## 4. Serveri quraşdırmaq

**Administrator** PowerShell-də:

```powershell
cd C:\Zeka
powershell -ExecutionPolicy Bypass -File infra\windows\zeka-server.ps1 -Domain zeka.example.az -Install
```

Skript bunları edir:
- `Zeka` adlı tapşırıq yaradır və tapşırıq hər açılışda başlayır, istifadəçi daxil olmasa da;
- server düşəndə onu 1 dəqiqə sonra yenidən başladır;
- elektrik şəbəkəsində kompüterin yatmasını söndürür.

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
| Dayandırmaq | `Stop-ScheduledTask Zeka` |
| Silmək | `Unregister-ScheduledTask Zeka` |
| Kodu dəyişmək | `data\access-code.txt`-i silin, sonra serveri yenidən başladın: yeni kod yaranır |

Məlumat `C:\Zeka\data`-dadır və restartda itmir. Ehtiyat nüsxə üçün serveri dayandırın, sonra bu qovluğu kopyalayın.

## Məhdudiyyətlər

- Windows-da bir proses işləyir (`--workers` yalnız Linux və macOS-dadır). Təxminən 270 sorğu/san çəkir, demo üçün yetir.
- Kompüter və ya internet kəsiləndə sayt da açılmır.
- Bu, demo rejimidir: parolsuz giriş, yalnız ortaq kodla qorunur. Real istifadəçilər və məlumat üçün `ZEKA_MODE=prod` lazımdır (`deploy.md`).
