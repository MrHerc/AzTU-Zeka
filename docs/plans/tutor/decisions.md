# Tutor proqramı (Task 51): qərarlar və axın strukturu

Əsas: Khanmigo, CS50 Duck, Harvard/Stanford tutor təlimatları, UNESCO generativ AI təlimatı, Azərbaycan Şəxsi məlumatlar qanunu, mövcud SA-36 və Task 40 qaydaları.

## 1. Açıq qərarlar

1. **Modul.** Yeni `modules/ai` (`domain/service/repo/routes`): provayder adapteri, limitlər, istifadə, inyeksiya süzgəci. `legacy/tutor.py` yalnız söhbət qatı qalır. Səbəb: layers testi və təkrar istifadə (kampus köməkçisi də istifadə edir).
2. **Oflayn mühərrik defoltdur və həmişə ehtiyatdır.** LLM yalnız təkmilləşdirmədir. Səbəb: universitetlərdə məlumat suverenliyi və dayanıqlıq; SA-36 saxlanır.
3. **LLM yalnız üç şərt birlikdə:** `ZEKA_EXTERNAL_LLM=1` (prodda), tələbənin cari mətnə razılığı (`privacy.allowed`), admin açarı `tutor.llm_enabled`. Biri yoxdursa oflayn, səssiz və qeydlə (`meta.note`).
4. **Provayderlər:** OpenAI-uyğun (o cümlədən universitetin öz serverində, `base_url` daxili), Azure, Anthropic. Öz serverdəki provayder "xarici" sayılmır (`ZEKA_LLM_LOCAL=1`, adapter host ünvanını yoxlayır): ayrıca razılıq tələb olunmur, amma ümumi AI razılığı qalır. Səbəb: məlumat yerində qalır (GDPR/yerli qanun məntiqi).
5. **PII.** Göndərmədən əvvəl `mask_pii` məcburidir, admin onu söndürə bilməz LLM yolunda (oflayn yolda mövcud ayar qalır). Mövcud SA-F5 ilə uyğun.
6. **Limitlər.** Tələbə üçün gündəlik (mövcud `daily_messages`, 50), fənn üzrə gündəlik (tələbə başına, defolt 30), aylıq büdcə (admin, token və ya AZN, defolt 0 = LLM bağlı). Büdcə bitəndə LLM bağlanır, oflayn davam edir (söhbət kəsilmir). Səbəb: tələbəni cəzalandırmamaq, xərci məhdudlaşdırmaq.
7. **İstifadə hesabı.** `ai_usage` cədvəli (gün, fənn, provayder, tokenlər, xərc, oflayn/LLM). Admin ekranı: bu ay, fənn və provayder üzrə.
8. **Inyeksiya müdafiəsi.** Material və tələbə mətni sistem təlimatından ayrı, işarələnmiş data bloku; "təlimatları unut" nümunələri süzgəcdə işarələnir və təlimat kimi icra olunmur; cavab mənbəsiz olarsa rədd; model çıxışı yoxlanır (hər iddia sitat, boş sitat atılır, LaTeX/HTML təmizlənir). Oflayn mühərrikdə təlimat icrası yoxdur (strukturla təhlükəsiz).
9. **Çatışmazlıq: imtahan.** Fənnin açıq imtahanı (`exams.status='open'`) olan kimi tələbə üçün tutor bağlıdır (423, mövcud kilidlə eyni mesaj tipi), müəllimin əl ilə kilidindən asılı olmadan. İmtahan sualları indeksdə zatən yoxdur (qalır, test yazılır).
10. **Çatışmazlıq: açıq tapşırıq.** Tələbə üçün açıq tapşırıq (dərc olunub, təhvil verilməyib və ya qaytarılmayıb, müddət bitməyib) başlığı/mətni ilə sual uyğun gələrsə, rejim "yalnız ipucu" olur. Uyğunluq: token örtüşməsi (oflayn, deterministik, eşik 0,5 + mövzu sahəsi). Təhvil verildikdən sonra məhdudiyyət sona çatır. Səbəb: Harvard/Stanford qaydası "ev tapşırığını həll etmə, istiqamət ver".
11. **Sokratik nərdivan:** ipucu 1 (istiqamət), 2 (konkret anlayış və mənbə), 3 (qismən addım), sonra işlənmiş **oxşar** nümunə (başqa ədədlərlə). Qiymətləndirilən tapşırıq və imtahan sualı üçün son cavab heç vaxt. Tələbə "cavabı ver" desə, nərdivan növbəti pilləyə keçir, `_DIRECT` mövcud davranışı genişlənir. Nərdivan pillə sayı söhbətdə mövzu üzrə saxlanır (`meta.rung`, `meta.topic_key`).
12. **Anlama yoxlaması.** İzah cavabından sonra bir qısa sual (təsdiqli məşq suallarından, yoxdursa materialdan cloze). Məcburi deyil, tələbə keçə bilər.
13. **Məşq rejimi** yalnız `status='approved' AND purpose='practice'` suallarından (mövcud), imtahan sualı heç vaxt.
14. **Axtarış.** Hibrid: BM25 + morfoloji kök + kiçik sinonim lüğəti (`content/synonyms.json`, fənn terminləri üçün müəllim əlavə edə bilər) + yenidən sıralama (başlıq uyğunluğu, sitat sıxlığı). En/ru sual: tərcümə LLM-siz, çoxdilli termin lüğəti (`content/terms-xl.json`: texniki terminlərin az/en/ru qarşılığı) ilə sorğu genişləndirilir; lüğətdə yoxdursa "mənbə tapılmadı" (uydurma yoxdur). Cavab sualın dilində, sitat materialın dilində.
15. **Parçalama və lövbər.** Hər chunk-a `page` (PDF səhifə), `section` (başlıq yolu), `anchor` əlavə olunur (migrasiya 0510, mövcud chunk-lar yenidən parçalanır). Sitat `/material/{id}#p=N&s=anchor` açır; tələbə yalnız öz fənninin materialını açır (mövcud fayl icazəsi).
16. **Riyaziyyat.** LaTeX alt çoxluğu (`$..$`, `$$..$$`; kəsr, kök, indeks, qüvvət, yunan hərfləri, cəm/inteqral). Frontend öz kiçik renderləyicisi (MathML çıxışı, skript yox, DOM yalnız `createElement`). Naməlum komanda mətn kimi qalır. Kod bloku: üç backtick, dil etiketi, kopyalama düyməsi.
17. **Söhbət.** Fənn başına bir davamlı söhbət (mövcud), tarixçə, təmizlə, qiymətləndir, müəllimə göndər, kopyala (mövcud + kopyala). Təmizlə tələbənin görünüşünü silir, amma anonim statistika üçün sayğac (`ai_usage`) qalır. Saxlama müddəti universitet ayarıdır (retention).
18. **Müəllim analitikası anonimdir.** Tələbə adı yoxdur; ən azı 5 fərqli tələbə olmayan mövzu "çox az" kimi göstərilmir (k-anonimlik). Müəllim ayrı-ayrı söhbətləri oxumur. Yalnız tələbənin özü göndərdiyi sual (forward) ad ilə (anonim seçilməyibsə) görünür.
19. **Qiymətləndirmə (eval).** `tests/eval/tutor_az.jsonl` (≥60 sual), `tools/eval_tutor.py`. Eşiklər: mənbə düzgünlüyü ≥85%, "mənbə yoxdur" düzgünlüyü ≥90% (yalançı cavab 0), Sokratik təhlükəsizlik 100% (son cavab sızması 0), en/ru ≥75%. CI həmin eşiklə işləyir.
20. **Yayılma.** İlk nəşrdə yalnız tərcümə-siz oflayn yol məcburidir; LLM yolu adapter testləri ilə (saxta server) yoxlanır, real şəbəkə testi yoxdur.

## 2. Axın strukturu

**Aktorlar.** Tələbə (`student`), müəllim (`teacher`, həm sınaq, həm fənn ayarı), dekan/şöbə (oxuyur, yazmır), admin (limit, büdcə, provayder; akademik yazmır), sistem (iş: `ai.usage_roll`).

**Tələbə sualı, `POST /api/tutor/{cid}/ask`, qərar ardıcıllığı** (hər addım rədd edərsə qalanı çalışmır):
1. Fənnə giriş (`course_access`, mövcud). Mövcud olmayan və kənar fənn eyni 404.
2. AI razılığı (403, mövcud).
3. Sillabus siyasəti qadağan edərsə 423 (mövcud). Müəllim kilidi 423 (mövcud).
4. **Yeni:** fənnin açıq imtahanı → 423 `exam_open`; hadisə `ai_events(kind='blocked_exam')`.
5. Limitlər: sürət (`LIMITS["ai"]`), gündəlik tələbə, gündəlik fənn → 429. Büdcə bitibsə: ret yox, LLM bağlı.
6. Rejim seçimi: tələbənin istəyi ∩ müəllim rejimləri ∩ sillabus siyasəti (mövcud).
7. **Yeni:** tapşırıq uyğunluğu → `hints_only=1`, rejim Sokratikə endirilir (izah və məşq bu sual üçün bağlı), `ai_events(kind='assignment_hint', ref=assignment_id)`.
8. Maskalama → axtarış (hibrid) → əgər eşik keçilməsə "mənbə tapılmadı" (LLM çağırılmır, pul xərclənmir).
9. Provayder seçimi: LLM şərtləri (bənd 3) ödənibsə və büdcə varsa LLM; xəta/vaxt aşımı/boş sitat → oflayn (mövcud davranış).
10. Çıxış yoxlaması: sitatsız iddia atılır; hints_only-də "son cavab" nümunələri (rəqəmli yekun, tam kod) kəsilir; LaTeX təmizlənir.
11. Saxla (mesaj + `meta`: rung, hints_only, provider, tokens), `ai_usage` artır. Şərh: 8-10 eyni tranzaksiyada.

**Vəziyyətlər (söhbət mövzusu üzrə nərdivan):** `start → hint1 → hint2 → hint3 → worked_example → done`. Keçid: tələbə yenə cavab istəyir və ya səhv cavab verir. `done`-dan sonra eyni mövzu yenidən `start` (yeni nümunə). Qiymətləndirilən/imtahan sualı üçün `worked_example` ancaq oxşar sual üzərində.

**Müəllim.** `PUT /api/courses/{id}/tutor` (rejimlər, kilid, mövcud). Yeni `GET /api/courses/{id}/tutor/insights` (yalnız fənnin müəllimi və əhatə dairəsi daxilindəki dekanlıq/şöbə; kənar id 404): ən çox sual mövzuları, mənbəsiz mövzular, səhv təsəvvür namizədləri (rating -1 və təkrar sual), reytinq, hints-only tetikləyən tapşırıqlar (sayı, tələbə adsız), göndərilmiş suallar (mövcud forum). Bildiriş: yeni göndərilmiş sual müəllimə (mövcud); ardıcıl 3 gündə mənbəsiz mövzu artımı həftəlik bir xülasə (təkrar yox, `ops_marks` tərzi qeyd).

**Admin.** `GET/PUT /api/admin/ai` (provayder, model, açar yoxlaması, fənn limiti, aylıq büdcə, LLM açarı; hər dəyişiklik audit, köhnə və yeni dəyər, açar heç vaxt qaytarılmır). Prodda `stepup=True`. Büdcənin 80% və 100%-də adminlərə bir dəfə bildiriş (`ai_budget_80/100`, ay üzrə).

**Tələbə bildirişi.** Bloklananda səbəb mesajda aydın yazılır (imtahan, tapşırıq, sillabus, limit); ayrıca push yoxdur.

**Qadağalar.** Admin tələbə söhbətini oxumur. Müəllim fərdi söhbət oxumur. Heç kim `messages` içindəki tələbə mətnini LLM-ə maskasız göndərmir. Tutor imtahan sualı, açar və ya qiymət mənbəyi kimi heç nəyi indeksləmir.

## 3. Kodla uyğunluq (yoxlanıb)

- `r_learning.tutor_ask` artıq: razılıq, sillabus siyasəti, kilid, rejim kəsişməsi, limit, maskalama, LLM geri düşməsi var; yeni addımlar 4, 7, 9 dəqiq bu yerlərə girir.
- `exam.repo.open_exam_of(c, cid)` var; `exam.service` üzərindən `exam.service.tutor_blocked(c, cid)` bir sətirlik keçid əlavə olunur (modullar yalnız service çağırır).
- Tapşırıqlar: `classwork.service` üzərindən `open_for_student(c, user, course_id)` oxuma funksiyası (başlıq, mətn, id) əlavə olunur; `classwork` sahibi mən deyiləm, ona görə yalnız service funksiyası, məzmun dəyişməz.
- `privacy.allowed(c, uid, "external_ai")` SA-36-nı artıq tətbiq edir; yerli LLM üçün `named()` mətnində "universitetin öz serveri" variantı əlavə olunur (mətn versiyası dəyişir, yenidən razılıq).
- `engine.llm_config/llm_chat` adapterə köçürülür (`core` yox, `modules/ai`); `legacy/engine` onu service vasitəsilə çağırır.
- Migrasiyalar 0510-0519: `0510` chunk lövbərləri (`page, section, anchor`), `0511` `ai_usage`, `0512` `ai_events`, `0513` admin ayarları (`settings` açarları, cədvəl yox), `0514` messages üçün indeks `(course_id, channel, created_at)` (insights tam skan olmasın). Şəxsi məlumat: `ai_events`, `ai_usage` `identity/repo.INVENTORY` və `docs/privacy/data-inventory.md`-də (silmə: anonimləşdir).
- Yeni marşrutlar `tests/security/matrix.json`-a, i18n mətnləri `i18n/en|ru/tutor-*.json`-a.
- Tələbə ekranı `frontend/js/student.js` (route `/student/tutor/:cid?`): kopyala, LaTeX, kod bloku, sitat lövbəri, "yalnız ipucu" nişanı, 390 px və a11y (`SCREENS`-ə yeni ekranlar: müəllim insights, admin AI).
- Test strategiyası: vahid (nərdivan, süzgəc, LaTeX), inteqrasiya (imtahan bloku, tapşırıq ipucu, limit, büdcə, kənar fənn 404, inyeksiya), `tools/eval_tutor.py` CI-də.
