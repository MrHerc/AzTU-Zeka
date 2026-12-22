# Birgə qəbul: yekun yoxlama (2026-12-22)

**Hökm: KEÇDİ.** 57 tapıntının hamısı düzəlib. Bunlardan ikisi (LANG-15, LANG-20) yarımçıq idi; bu addımda tamamlandı.
Yoxlayan düzəlişləri yazmayıb. Hökm real universitet məlumatı ilə sınaq deyil: aşağıda «Yoxlanmayanlar»a baxın.

## Necə yoxlandı

- Hər tapıntı təzə nüsxədə təkrarlandı: port 5640, `--reset` ilə demo bazası.
- STAFF-1, 2, 3, 4, 6 və 10 ayrıca prod rejimində yoxlandı. Yeni baza `manage.py import` ilə təlimatın sırası ilə dolduruldu.
- `d737eaa..HEAD` fərqi oxundu: backend, miqrasiyalar, JS, CSS, sənədlər. Tərcümə faylları sətir-sətir oxunmadı.
- İkinci dövrün 15 düzəlişinin (`a9a03ab`, `584d1b5`) kodu oxundu, testləri işlədildi. Onların hər biri ayrıca əl ilə təkrarlanmadı.

## Nə gəzildi

Skript hər rolun menyusunu və səhifələrdəki hər keçid növündən birini açdı.

| Rol | 1440 px (az, en, ru) | 390 px (az, en, ru) |
|---|---|---|
| Tələbə | 279 səhifə | 279 |
| Müəllim | 285 | 285 |
| Kafedra müdiri | 123 | 123 |
| Dekanlıq | 153 | 153 |
| Tədris hissəsi | 93 | 93 |
| Rəhbərlik | 138 | 138 |
| Administrator | 192 | 192 |

Cəmi 2526 açılış. JS xətası, 4xx və 5xx cavabı, yana sürüşmə və boş səhifə yoxdur. Skript qəsdən verilən 404-ü tutdu.
Bu gəzinti səhifələri açır; bütün formaları göndərmir.
Prod rejimində hər rolun menyusu açıldı: «demo», «sintetik» və «pilot» sözləri yoxdur. İstisna bilik bazasındakı qaralamaların mənbəyidir.

## 57 tapıntı

| Qrup | Vəziyyət |
|---|---|
| DAY-1..17 | hamısı düzəlib |
| STAFF-1..18 | hamısı düzəlib |
| LANG-1..14, 16..19 | düzəlib |
| LANG-15, LANG-20 | yarımçıq idi, burada tamamlandı |
| SEC-1, SEC-2 | düzəlib |

## Bu addımda tapılanlar və düzələnlər

Hər birinin testi düzəlişsiz düşür.

1. **LANG-20.** Rusca menyuda dekanlığın, tədris hissəsinin, rəhbərliyin və administratorun uzun adları kəsilirdi. İndi ad ikinci sətrə keçir.
2. **LANG-15.** Audit jurnalında «#1 genesis …: mail, sink» yazılırdı. İndi üç dildə sözlə yazılır. Bazadakı sətir dəyişmir.
3. **Yeni.** Yeni universitetdə Radar və rəhbərlik səhifələri brauzer xətası verirdi: bir həftəlik qrafikin xətti boş alınırdı. `core.js`-də düzəldi. Prod gəzintisinin testi indi hər konsol xətasında düşür.

Kod oxunanda şübhəli görünən üç yeri ikinci dövr artıq düzəltmişdi: ekran genişlənəndə donan səhifə, köhnə sənədin açılması, imtahan planında çətinlik adı.

## Açıq qalanlar

- Audit jurnalının «Təfərrüat» sütunu texnikidir: bəzi sətirlərdə kodlar və `2026-12-19` şəklində tarix qalır.
- Audit jurnalında giriş sətrində şəxsin adının altında rol kimi «Sistem» yazılır.
- Audit və dəftər süzgəcləri şəxsi hələ nömrə ilə istəyir.
- Bir neçə menyu adı səhifə başlığından qısadır, məsələn «Bələdçi» və «Bələdçi mərkəzi».
- axe-ın tövsiyə qaydası (`heading-order`, orta səviyyə) Radar, rəylər və profil səhifələrində qalır. WCAG qaydalarının pozuntusu tapılmadı.
- Real universitetdə hər qrupun təhsil forması (əyani və ya qiyabi) yazılmalıdır. Yazılmayıbsa, arayış verilmir.
- Prod-da ingiliscə arayış üçün reyestrdə ingiliscə adlar və təhsil müddəti olmalıdır. Yoxdursa, sistem nəyin çatmadığını deyir.
- Bilik bazasının 17 nümunə məqaləsi prod-da qaralamadır. Dərcdən əvvəl universitet onları yoxlamalıdır.

## Yoxlanmayanlar

- Real dil modeli, SMTP, push xidməti, Safe Exam Browser və universitetin real məlumatı.
- 0154, 0543, 0533 və 0534 miqrasiyaları real köhnə baza üzərində. Onlar yalnız demo və test bazalarında işləyib.
- Bir neçə server, yük altında iş, real telefon, Safari və Firefox.
- Tam test dəsti lokal işlədilmədi; onu GitHub işlədir.

## Sonradan bağlanan

- Arayış təhsil formasını qrupdan götürür (əyani və ya qiyabi). Qrupda yoxdursa, sənəd rədd olunur və səbəb yazılır (0155).
- Arayışdakı cari semestr tələbənin fənni olan, gedən semestrdir: tarix reyestrdəndir, profil mətnindən deyil. Belə semestr yoxdursa, cümlə yazılmır (yay məktəbi də yalnız orada oxuyana yazılır). Profildən iki istifadəsiz sahə çıxarılıb.
- Demo qrupları qəbul ilini (2025) saxlayır, köhnə demo bazaları da (0156): redaktə forması onları saxlayır.
- Əvvəl verilmiş 112 sənədin 672 görünüşü bu dəyişikliklərdən əvvəl və sonra hərfi-hərfinə eynidir.
