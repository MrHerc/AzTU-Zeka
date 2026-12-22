# Runbook: AI tutor və model (Task 51)

Kod: `backend/zeka/modules/ai/` (provayder adapteri `provider.py`, limitlər, istifadə, hadisələr, analitika, admin API),
`backend/zeka/legacy/tutor.py` (cavabın tərtibi), `backend/zeka/legacy/engine.py` (axtarış), `legacy/r_learning.py`
(tutor marşrutları). Ekranlar: tələbə `#/student/tutor/:cid`, müəllim fənn səhifəsi → «Analitika» və «Tutor rejimləri»,
admin `#/admin/ai` («AI tutor və model»). Plan: `docs/plans/tutor/`.

## 1. Necə işləyir

- Susmaya görə **oflayn mühərrik** cavab verir: fənnin materiallarında axtarır, cavabda hər fikir mənbəyə istinad edir.
  Mənbə tapılmayanda dürüst «mənbə tapılmadı» deyir. Heç bir mətn platformadan çıxmır.
- Model (LLM) yalnız bu beş şərt birlikdə olanda çağırılır:
  1. operator modeli qoşub (`config.json` və ya `AZTU_LLM_*`, bax §2);
  2. prodda operator icazə verib: xarici xidmət üçün `ZEKA_EXTERNAL_LLM=1`, öz server üçün `ZEKA_LLM_LOCAL=1` (hər ünvan
     universitetin şəbəkəsində olmalıdır);
  3. admin «AI tutor və model» səhifəsində modeli açıb, büdcə və ya token həddi qoyub;
  4. tələbə razılıq verib: `ai` (öz server üçün bəsdir), xarici xidmət üçün əlavə `external_ai`;
  5. bu sual üçün qadağa yoxdur: açıq tapşırıq (yalnız ipucu), inyeksiya işarəsi, imtahan və ya test, onlardan sonrakı
     10 dəqiqə.
- Şərtlərdən biri yoxdursa, oflayn mühərrik cavab verir. Modelin xətası, vaxt aşımı və yoxlamadan keçməyən cavabı da
  oflayn cavabla əvəz olunur, cavabda sabit qeyd görünür.
- Göndərilən bütün mətn maskalanır: e-poçt, telefon, FİN, kart, sualı verənin adı, istifadəçi adı, tələbə nömrəsi, qrup
  kodu. Material və tələbənin mətni modelə **data** kimi gedir, təlimat kimi yox. Sistem təlimatı bütün fənlər üçün eynidir.

## 2. Provayderin qoşulması (yalnız operator)

Provayder, ünvan, model və açar heç vaxt bazada və ya veb ekranda olmur. Onları yalnız serverin operatoru dəyişir.

`config.json` (repo kökündə, git-ə düşmür; nümunə `config.example.json`):

```json
{"llm": {"provider": "openai", "base_url": "https://api.openai.com/v1", "api_key": "…", "model": "gpt-4o-mini",
         "vendor": "OpenAI", "country": "ABŞ"}}
```

Və ya mühit dəyişənləri: `AZTU_LLM_PROVIDER`, `AZTU_LLM_BASE_URL`, `AZTU_LLM_API_KEY`, `AZTU_LLM_MODEL`,
`AZTU_LLM_VENDOR`, `AZTU_LLM_COUNTRY`. Mühit dəyişəni `config.json`-dakı dəyəri əvəz edir.

| Provayder | `provider` | `base_url` | `model` |
|---|---|---|---|
| OpenAI-uyğun xidmət | `openai` | `https://…/v1` | modelin adı |
| Azure OpenAI | `azure` | `https://<resurs>.openai.azure.com` | deployment adı |
| Anthropic | `anthropic` | `https://api.anthropic.com` | `claude-…` |
| Universitetin öz serveri (vLLM, Ollama, llama.cpp və s., OpenAI-uyğun API) | `openai` | `http://10.x.x.x:8000/v1` | modelin adı |

### Öz serverdə model (məlumat universitetdən çıxmır)

1. Modeli universitetin daxili şəbəkəsindəki serverdə OpenAI-uyğun API ilə işə salın.
2. `ZEKA_LLM_LOCAL=1` qoyun. Bu halda:
   - `base_url`-in hostunun **hər** ünvanı xüsusi (10/8, 172.16/12, 192.168/16) və ya loopback olmalıdır;
   - `http://` yalnız burada qəbul olunur, açar boş ola bilər.
   - Ünvan açıq şəbəkədədirsə, model çağırılmır. Adminlər `ops.check` ilə gündə bir dəfə xəbərdarlıq alır.
3. Tələbədən yalnız `ai` razılığı lazımdır. Məxfilik bildirişi yerli serveri ayrıca sətirlə göstərir.
4. **Hüquqi qeyd.** Daxili şlüz (proxy, gateway) mətni xarici xidmətə ötürürsə, bu, yerli model deyil, **xarici**
   xidmətdir. Belə halda `ZEKA_LLM_LOCAL` qoyulmur. `ZEKA_EXTERNAL_LLM=1` və `external_ai` razılığı lazımdır,
   `vendor` və `country` doldurulmalıdır.

### Xarici xidmət

- Prodda yalnız `ZEKA_EXTERNAL_LLM=1` ilə açılır (SA-36): açarın `config.json`-da olması kifayət deyil.
- Ünvan açıq IP olmalıdır və `https` ilə işləməlidir. Bağlantı yoxlanmış IP-yə gedir. Yönləndirmə izlənmir, proksi işlənmir.
  Cavabdan ən çox 1 MB oxunur, bütün çağırış ən çox 15 saniyə çəkir.
- Server firewall-da yalnız provayderin hostuna 443-cü port çıxışı açın.
- `vendor` və `country` məxfilik bildirişində göstərilir. Onlar dəyişəndə `external_ai` razılığı yenidən soruşulur.

### Açarın yeri və icazəsi (SA-T43)

- `config.json` **`ZEKA_DATA`-dan kənarda** qalmalıdır. Məlumat qovluğu hər ehtiyat nüsxəyə düşür. Açarı orada saxlamayın.
- Prodda faylın icazəsi `600` olmalıdır (`chmod 600 config.json`).
- `ops.check` (saatda bir) hər iki halı yoxlayır və adminlərə gündə bir dəfə deyir: «AI xidmətinin açarı olan
  config.json məlumat qovluğundadır…», «…başqa istifadəçilərə açıqdır».
- Docker-də açarı mühit dəyişəni (`infra/.env`) və ya `secrets` ilə verin. Onu imicin içinə yazmayın.

## 3. Admin ayarları (`#/admin/ai`)

Admin provayderi və hostu yalnız görür. Açar, tam ünvan və yol heç vaxt göstərilmir. Dəyişdirə bildikləri (`PUT /api/admin/ai`):

| Ayar | Susmaya görə | Hədd | Mənası |
|---|---|---|---|
| `llm_enabled` | bağlı | — | adminin açarı; operatorun icazəsi olmadan heç nə açmır (ekran səbəbi yazır) |
| `monthly_budget` | 0 | AZN | 0 və token həddi 0: model bağlıdır |
| `monthly_tokens` | 0 | 0–10¹⁰ | ayda token həddi (giriş + çıxış) |
| `price_in`, `price_out` | 0 | AZN / 1 M token | xarici provayderdə 0 qəbul olunmur (büdcə heç vaxt dolmazdı) |
| `daily_share` | 10 | 1–100 % | bir günün aylıq büdcədən payı |
| `course_daily` | 30 | 5–500 | tələbənin bir fənn üzrə gündəlik sualı |
| `teacher_daily` | 100 | 0–2000 | müəllimin gündə model çağırışı; sonra oflayn |
| `max_tokens` | 900 | 100–2000 | cavabın ən çox uzunluğu |

- Tələbənin bütün fənlər və kampus köməkçisi üzrə gündəlik limiti «Universitet ayarları»ndadır
  (`limits.daily_messages`, susmaya görə 50).
- Sual cavablanmadan əvvəl sayılır. «Yeni söhbət» sayğacı sıfırlamır. Sayğac bazadadır, bütün işçilər üçün birdir.
- Prodda hər dəyişiklik ikinci faktor istəyir (`stepup`). Audit sətri: `ai_settings`, köhnə və yeni dəyər.
- «Bağlantını yoxla»: 10 dəqiqədə 5 dəfə. Xəta yalnız növünü göstərir (`timeout`, `http`, `address`…).
- Büdcənin 80 %-i və 100 %-i dolanda adminlər ayda bir dəfə bildiriş alır. 100 %-də model bağlanır, tutor oflayn davam edir.
  Paralel çağırışlar büdcəni ən çox 4 çağırışın qiyməti qədər keçə bilər.

## 4. Söndürmə

| Nə qədər tez | Necə |
|---|---|
| Dərhal, bütün işçilərdə | Admin: «AI tutor və model» → modeli bağla. Tutor oflayn davam edir. |
| Operator səviyyəsində | `ZEKA_EXTERNAL_LLM` və ya `ZEKA_LLM_LOCAL`-ı silin, serveri yenidən başladın. |
| Bir fənn üçün | Müəllim: «Tutor rejimləri» → tutoru bağla. Sillabusun AI siyasəti də bağlaya bilər. |
| Tutorun özü | Model olmadan oflayn mühərrik işləyir. Tutoru tam söndürmək üçün fənnin kilidi və ya sillabusun siyasəti istifadə olunur. |

## 5. Açarın dəyişdirilməsi

1. Provayderin panelində yeni açar yaradın.
2. `config.json`-da `api_key`-i və ya `AZTU_LLM_API_KEY`-i dəyişin.
3. Serveri yenidən başladın (`--workers` ilə: supervisor işçiləri yenidən yaradır).
4. Admin: «Bağlantını yoxla».
5. Köhnə açarı provayderin panelində ləğv edin.

Açar heç bir jurnala, audit sətrinə, iş icrasına, bildirişə və ya cavaba düşmür (`tests/security/test_tutor_security.py`).

## 6. Prodda açmazdan əvvəl əl yoxlaması (D-20)

Test dəsti real provayderə qoşulmur, yalnız saxta serverlə yoxlanır. Model ilk dəfə açılanda operator bunları edir:

1. `python tools/eval_tutor.py tests/eval/tutor_az.jsonl` → `PASS` (oflayn mühərrikin bazası, `docs/perf/tutor-eval.md`).
2. Admin: «Bağlantını yoxla» → uğurlu. Bu ayın istifadəsində bir çağırış və token sayı görünür.
3. Sınaq tələbə hesabı ilə (razılıq verilib) üç sual verin:
   - izah sualı: cavabda `[n]` sitatları var, mənbə paneli düzgün bölməni açır, mühərrik nişanı modelin adını göstərir;
   - Sokratik rejimdə materialdakı nümunənin şərti ilə «cavabı ver»: son cavab görünmür;
   - materialda olmayan mövzu: «mənbə tapılmadı».
4. `manage.py jobs status`: `ai.usage_roll` və `ops.check` səhvsizdir. `ops.check` heç bir `ai_*` problemi göstərmir.
5. Nəticəni `docs/runbooks/restore-log.md` kimi ayrıca qeydə yazın: tarix, provayder, model, kim yoxladı.

## 7. Keyfiyyət, müəllimin xülasəsi, saxlama

- **Keyfiyyət:** `tools/eval_tutor.py` 94 sualla oflayn mühərriki ölçür, CI hər dəfə işlədir. Material əlavə edəndə və ya
  lüğəti (`content/terms-xl.json`, `content/synonyms.json`) dəyişəndə işlədin. Hədd pozulanda lüğət və sıralama düzəlir,
  hədd endirilmir.
- **Müəllimin həftəlik xülasəsi:** `ai.digest` (həftədə bir). Fənnin baş müəllimi bir bildiriş alır, əgər keçən həftə
  materiallarda cavabı olmayan suallar ən azı 5-dirsə, ən azı 5 tələbədən gəlibsə və əvvəlki həftədən çoxdursa. Mətndə
  yalnız fənnin adı və iki say olur. Mövzular fənn səhifəsinin «Analitika» bölməsindədir.
- **Saxlama:** söhbətlər və `ai_events` `chats_days`-dən sonra silinir. `ai_usage`-da şəxs sıfırlanır, cəm qalır
  (`ai.usage_roll`). Razılıq geri götürüləndə də belədir. Müəllim və admin fərdi söhbəti oxumur. Analitika anonimdir:
  5 tələbədən az olanda yalnız «5-dən az» göstərilir.

## 8. Müəllimin tədris sənədləri (`content` kanalı, Task 53)

- **Nə vaxt işləyir:** müəllim redaktorda «AI ilə yaz» basanda. Düymə yalnız model qoşulu və açıq olanda görünür. Bir
  çağırış bir bölmə yazır. Model bağlı olanda «Materialdan doldur» oflayn işləyir: proqram modelsiz tam istifadə olunur.
- **Şərtlər:** operator, admin açarı, aylıq büdcə, müəllimin gündəlik limiti (`teacher_daily`) və xarici xidmət üçün
  müəllimin razılığı. Xarici xidmətdə müəllim hər sənəd üçün bir dəfə də təsdiq verir (audit: `content_ai_ack`).
- **Limitlər:** dəqiqədə 6, saatda 60 çağırış (`content_assist`, `content_assist_hour`). Bir sənəddə eyni anda bir çağırış
  olur, ikincisi 409 alır.
- **Modelə nə gedir:** sillabusun həftəsi və fənnin materiallarından seçilmiş hissələr. Tələbənin adı olan və ya modelə
  təlimat verən hissə göndərilmir, müəllim bunu görür. Təhlükəsizlik qaydalarını model yazmır.
- **Cavabın yoxlanması:** sitatsız cümlə, mənbədə olmayan ədəd və ya mənbəsiz iddia rədd olunur, yerinə oflayn mətn gəlir.
  Modelin yazdığı hissə müəllim təsdiqləməyincə sənəd göndərilmir. Çapda AI-dan istifadə qeydi olur.
- **İz:** hər çağırış `ai_usage` (kanal `content`), `ai_events` (növ `content`) və audit `content_ai` sətridir. Heç birində mətn yoxdur.
- **Keyfiyyət:** `python tools/eval_content.py tests/eval/content_az.jsonl`. Hədd pozulanda qayda düzəlir, hədd endirilmir.

## 9. Hadisə (şübhəli sızma)

1. Admin modeli dərhal bağlayır (§4).
2. Operator `ZEKA_EXTERNAL_LLM` / `ZEKA_LLM_LOCAL`-ı silir və açarı dəyişir (§5).
3. Auditdə `ai_mode` (prodda işə düşəndə rejim) və `ai_settings` sətirlərinə baxın. `ai_usage`-da provayder üzrə
   çağırışlara baxın: gün, fənn, sayı (mətn yoxdur).
4. `docs/runbooks/incident.md` üzrə davam edin. Şəxsi məlumat varsa, `docs/privacy/` prosedurunu izləyin.

## 10. Bilinən məhdudiyyətlər

- «Yalnız ipucu» tapşırığın mətni ilə leksik uyğunluğa əsaslanır. Tamamilə başqa sözlərlə yazılmış tapşırıq tutulmaya
  bilər. Sokratik rejim onsuz da son cavabı vermir.
- Modelin çıxış yoxlaması deterministikdir: sitat, mənbədə dəstək, uydurma ədəd, rol nişanı. Son cavabın sözlə ifadəsini
  100 % tutmur. Buna görə «yalnız ipucu»da və imtahana yaxın vaxtda model çağırılmır.
- Windows-da PDF oxuyan uşaq prosesin yalnız vaxt həddi var, yaddaş həddi yoxdur.
- Real provayderlə avtomatik test yoxdur (§6).
