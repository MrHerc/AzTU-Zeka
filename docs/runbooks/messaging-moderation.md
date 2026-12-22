# Runbook: mesaj şikayətləri və moderasiya

Kod: `backend/zeka/modules/messaging/` (`service.report`, `open_report`, `decide`, `incident`, `report_file`, `hide`,
`silence`, `purge`, `extract`), `backend/migrations/0521_messaging_moderation.sql`, `backend/manage.py messaging-extract`.
Testlər: `tests/integration/test_messaging_moderation.py`, `tests/integration/test_messaging_privacy.py`,
`tests/security/test_messaging_authz.py`. Task 52, MSG-12…MSG-15; təhlükəsizlik düzəlişləri MSA-09…MSA-19
(`docs/plans/messaging/security-amendments.md`).

## Kim nə görür

| Kim | Görür | Görmür |
|---|---|---|
| Söhbətin üzvü | öz söhbətini; başqasının mesajında «Şikayət et» | kimin şikayət etdiyini (MSA-19) |
| Sinif söhbətinin müəllimi | öz siniflərində tələbənin mesajını gizlədir, tələbəni 7 günlük susdurur | 1:1 söhbətə toxunmur, müəllimin mesajını gizlətmir |
| Akademik ofis (`messaging.moderate`) | şikayətlərin mətnsiz siyahısı; səbəb yazaraq açdığı şikayətin dondurulmuş surəti | söhbətin qalanı; tərəfi olduğu şikayət (MSA-11) |
| Fakültə əhatəli akademik ofis | yalnız tərəflərindən biri öz fakültəsinin tələbəsi olan şikayət | heyət↔heyət şikayəti |
| Administrator, rəhbərlik | yalnız universitet üzrə cəmlər (`GET /api/admin/messaging`) | heç bir mesaj, şikayət, ad |

## Şikayətə baxış

1. Üzv mesajı şikayət edir (`POST /api/messaging/messages/{id}/report`: səbəb təhqir, spam, təhdid, uyğunsuz məzmun və
   ya digər, qeyd ≤ 500 simvol). Şikayət anında surət dondurulur: mesaj, redaktədən əvvəlki mətni və ətrafındakı 5+5
   mesaj. Sinif söhbətində şikayətçi və müəllifdən başqa üzvlər «Üzv 1», «Üzv 2» yazılır, onların faylları surətə düşmür.
   Surət sonradan dəyişmir (trigger). Şəxs saatda ən çox 10 şikayət edir.
2. Akademik ofis «Mesaj şikayətləri» bildirişini və nişanı görür. Siyahıda yalnız tarix, səbəb, növ və vəziyyət var.
3. «Aç»: məcburi səbəb (10–500 simvol; mesajdan sitat gətirməyin, səbəb auditə düşür). Prod-da ikinci amil istənir. Hər
   açma və hər fayl yükləməsi `audit` sətridir (`messaging_review`, `#şikayət · səbəb`). Bir moderator saatda ən çox 30
   dəfə oxuyur; aşanda universitet-geniş akademik ofisə və adminlərə mətnsiz xəbərdarlıq gedir. Açan moderatordan başqası
   həmin şikayəti aça və qərar verə bilmir (409).
4. Qərar (`decide`): əsassız, xəbərdarlıq, ya da yazma məhdudiyyəti 7 və ya 30 gün (yalnız tələbəyə). Şikayətçi «Şikayətinizə
   baxıldı», müəllif yalnız tədbir olanda bildiriş alır; heç biri şikayətçini, mesajı və vaxtı adlandırmır. Bağlanmış
   şikayətin qərarı dəyişmir. Şikayətlərin sayı heç bir avtomatik nəticə vermir.
5. Məhdud tələbə oxuyur, şikayət edir, qəbul saatına yazılır və tapşırıq şərhi yazır; mesaj yazmır.

## İnsident

Təhdid, təqib və ya cinayət şübhəsi olduqda moderator «İnsident» seçir (`POST …/incident`, prod-da ikinci amil). Şikayət
bağlanır, söhbət 365 gün saxlamaya alınır: `retention.purge` onun mesajlarını, silinmiş və redaktədən əvvəlki mətni və
fayllarını silmir.

Surətdən kənar oxumaq yalnız əmrlə mümkündür, veb marşrutu yoxdur:

```bash
python backend/manage.py messaging-extract --report ID --by USERNAME --reason "Səbəb; yazılı icazə №, tarix" --out extract.json
```

- İcazəni **akademik ofisin rəhbəri yazılı** verir (məktub və ya əmr); onun nömrəsi `--reason`-a yazılır.
- `--by` aktiv akademik ofis hesabıdır (əsas rol və ya qrant). Əmr yalnız saxlamada olan insident şikayəti üçün işləyir;
  başqa halda çıxış kodu 2-dir və heç nə yazılmır.
- Fayla yalnız həmin söhbətin şikayətçisinin və müəllifinin mesajları düşür (silinmiş və redaktədən əvvəlki mətnlə).
  Fayl 0600 hüququ ilə yaradılır, mövcud fayl üzərinə yazılmır.
- `audit` sətri `messaging_extract`: kim, şikayət, səbəb, sətir sayı.
- Fayl yalnız icazədə adı çəkilən şəxsə verilir və iş bitəndə silinir.

## Saxlama

`limits.messaging_keep_days` (susmaya görə 730, 90–3650; «Universitet ayarları» → «Saxlama müddətləri»). Gündəlik
`retention.purge` daha köhnə mesajları və boş birbaşa söhbətləri, bitmiş məhdudiyyətləri və bağlanmış şikayətləri silir.
Silinmiş mesajın mətni və faylı, redaktədən əvvəlki mətn 30 gün qalır; bağlanmış şikayətin surəti qərardan 30 gün sonra
silinir (insidentdə saxlama bitəndə). Baxılmaqda olan şikayətin mesajı və faylı qalır.

## Xəbərdarlıqlar

`ops.check` heç bir aktiv akademik ofisin baxa bilmədiyi şikayətlərin sayını adminlərə gündə bir dəfə deyir («Baxa biləcək
moderatoru olmayan mesaj şikayətləri: N»). Həll: universitet-geniş akademik ofis qrantı olan, şikayətin tərəfi olmayan
əməkdaş təyin edin.

## Qəza açarı

«Universitet ayarları» → «Mesajlaşma» → «Mesajlaşma açıqdır» söndürüləndə bütün mesaj yazıları (göndərmə, redaktə,
silmə, söhbət və sinif söhbəti açma, fayl yükləmə) dərhal 503 alır, oxuma davam edir; şikayət, moderasiya və qərar
işləyir. Dəyişiklik köhnə və yeni dəyərlə `audit`-ə yazılır (`settings_change`).
