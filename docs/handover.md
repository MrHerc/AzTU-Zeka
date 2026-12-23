# Handover: Zəka, haradayıq

Yenilənib: 2026-12-23 (UTC). Sessiya konteksti sıxılanda, konteyner dəyişəndə və ya iş yarımçıq qalanda əvvəl bu faylı oxu.
Əvvəlki gedişin tam qeydi git tarixçəsindədir: `git show 584d1b5:docs/handover.md`.

## 1. Son vəziyyət

- Sahibin tapşırdığı bütün hissələr yazılıb: sillabus, cədvəl, qiymət bütövlüyü (Task 49), Classroom (50), AI tutor (51),
  mesajlar və qəbul saatları (52), müəllimin tədris sənədləri (53), tələbənin planlayıcısı (54).
- Hamısı birlikdə yoxlanıb: `docs/review/joint-acceptance-2026-12-22.md`, hökm **KEÇDİ**. 57 tapıntı və onların
  düzəlişlərinə rəyin 15 tapıntısı düzəlib. 2526 səhifə açılışı: 7 rol, az/en/ru, 1440 və 390 px, xəta yoxdur.
- R1 və R2 bağlanıb (`0550`, `tests/security/test_registry_seal.py`): ikinci faktorun açarları şifrəlidir, sənədlər və dərc
  olunmuş sillabuslar bazadan kənar açarla (`ZEKA_INTEGRITY_KEY_FILE`) imzalanır. Qalıq risk: `docs/security/threat-model.md`.
- Xırda qeydlər bağlanıb (0157, 0158, `tests/integration/test_registry_and_logs.py`): sözlə audit, ad və kodla süzgəc, qiyabi təhsil müddəti,
  başlıqların ardıcıllığı. Dəyişikliyin rəyi 9 xırda nöqsan tapdı, hamısı düzəlib.
- İkinci dövrə (12 qeyd) də bağlanıb: imtahanın açılıb-bağlanması təsdiq soruşur və vaxtı universitetin saatı ilə göstərilir, buraxılmayan
  tələbəyə istisna `/office/exams`-də verilir, tələbə imtahan balını və cəmi «Qiymətlərim»də görür, ləğv olunan sənədin sahibinə bildiriş
  gedir, müraciətlər növbəsinin oxunuşu auditə yazılır, dəstək bildirişində sorğunun mətni yoxdur, giriş səhifəsində kömək var.
- «Bələdçi mərkəzi» 8 rolun hamısı üçündür (`content/guide.json`, 108 məqalə, üç dil). DPIA layihəsi `docs/privacy/dpia.md`-dir.
  Rəyin təsdiqlənən 63 tapıntısı düzəlib. DPIA iki boşluq tapdı, bağlandı: dekanlıq Radar-da yalnız öz fakültəsini görür;
  administrator və rəhbərlik müraciətin mətnini, yazışmanı və faylları oxumur (`tests/security/test_staff_scope.py`).
- Render (`zeka-aztu.onrender.com`) `main`-i deploy edir, yoxlama `/healthz`.
- Hər proqramın planı, qərarları, təhlükəsizlik düzəlişləri və qəbulu `docs/plans/<key>/`-dadır
  (`syllabus`, `integrity`, `classroom`, `tutor`, `messaging`, `content`, `student`). Demo addımları `docs/DEMO.md`-dədir.

## 2. Sahibin qaydaları

- Cavablar Azərbaycan dilində, qısa cümlələrlə. Hər cavab iki şeylə bitir: nə yoxlanmayıb və qalan risk nədir.
- «İcazə verirəm sərbəstsən»: iş budağına, `main`-ə və yan budaqlara push etmək olar. Force-push, tag və PR birləşdirmək üçün
  soruşmaq lazımdır. PR yalnız sahib istəyəndə açılır.
- Keyfiyyət sürətdən əvvəl gəlir. Bir çox agent işlətmək olar. Model bölgüsü: plan və təhlükəsizlik Fable («Mythos» yoxdur,
  sahibə deyilib), qərarlar və axın Sonnet, tikinti, rəy, təkzib və düzəliş Opus.
- Açıq qərarda real praktikada tətbiq olunanı seç və sahibə de.
- Hər tapıntını ayrı agent təkzib etməyə çalışır, yalnız təsdiqlənən düzəlir.
- Heç vaxt yazma: Render giriş kodu, `infra/.env`, `infra/secrets/`, sahibin e-poçtu, subdomeni və kompüterinin detalları,
  tunnel tokeni, Forma №3-ün real faylları. Commit və PR-da model adı yalnız trailer-dədir:
  ```
  Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01B4Uw6xSbNQVAWJJdUbD22x
  ```

## 3. İş qaydası

- İş worktree-si `.claude/worktrees/winserver`, budaq `claude/tender-meitner-avsvvh-winserver`. Yoxlanan kod əvvəl ora push olunur,
  GitHub «CI» 12/12 yaşıl olanda eyni commit `main`-ə və `claude/tender-meitner-avsvvh`-ə fast-forward edilir. Sonra `main`-in CI və
  Security nəticəsinə də bax: Security yan budaqda işləmir, `bandit` əmrini əvvəlcədən lokal işlət (`security.yml`-dəki seçimlərlə).
- Tam dəst (4959 test) GitHub-dadır, lokalda yalnız toxunulan testlər işləyir. Bir push həmin budağın gedən CI-sını ləğv edir.
- Eyni commit-in ikinci budaqdakı CI-sı növbəni uzadır: təkrarını ləğv etmək olar.
- «Oxu, sonra yaz» yoxdur: kilid oxudan əvvəl götürülür (`store.begin`, modulun `repo.lock`-u); sübut `tests/integration/racing.py`.
- Windows işi client portlarını genişləndirir (WinError 10048); təsadüfi düşən test varsa, əvvəl səbəbini tap.

## 4. Nə qalıb

**Kodla bağlana bilən, başlanmayıb (sahibə təklif olunub)**
- `docs/perf/target.md` cədvəli boşdur: rəqəmlər real serverdən.
- Tək server: HA yoxdur.
- Fon işləri yük altında 0,8 s-ə qədər fasilə yarada bilir (`docs/perf/task42.md`, 2026-12-23): həddən aşağıdır, kiçik qeyd.

**Yalnız sahibin verə biləcəyi**
- Qərar (rəhbərlik): administrator Radar-ı və imtahan nəzarət lövhəsini görsünmü. İndi görür.
- Hüquqşünas: məxfilik bildirişi Radar-ı, oxşarlıq yoxlamasını və push xidmətini adla çəkmir.
- Real server, domen, SMTP, ikinci ehtiyat nüsxə yeri; köhnə sistemlərin ixracı; pilot fakültə.
- Hüquqşünas rəyi (DPIA-nın 10-cu bölməsində 14 sual və boş yerlər), pen test, real SEB sınağı, SSO və ASAN İmza, real LLM üçün provayder və büdcə.
- Render giriş kodunun dəyişdirilməsi.
- Release v1 (Task 44): `docs/runbooks/release-v1.md`.

**Sahibin kompüteri demo server kimi: quraşdırılıb və işləyir (2026-12-23).** `main`-i özü izləyir: `main`-ə push onu yenidən
başladır. Skript `infra/windows/zeka-server.ps1`, təlimat `docs/runbooks/windows-server.md`. Kompüterin yenidən
başladılmasından sonra özünün qalxması orada hələ görülməyib; ilk başlanğıc 23 dəqiqə çəkib, səbəbi bilinmir.
Repo private olarsa, yenilənmə üçün yalnız oxuyan deploy key lazımdır.

## 5. Heç vaxt sınanmayıb

Real dil modeli, SMTP, push xidməti, Safe Exam Browser, universitetin real məlumatı, real telefon, Safari və Firefox, bir neçə server.

## 6. Bərpa

1. `git fetch`, sonra worktree-lərin vəziyyəti (`git worktree list`). Push olunmayan iş konteyner ilə itir.
2. GitHub: `gh api repos/MrHerc/AzTU-Zeka/actions/runs`. Yalnız REST işləyir.
3. Dayanmış workflow: `Workflow({scriptPath, resumeFromRunId})`, jurnal `subagents/workflows/<run>/journal.jsonl`.

## 7. Artefaktlar

- Axın səhifəsi: https://claude.ai/artifact/WDM37Bwer3j77z8A1xt24y (mənbə `zeka-flow.html`, scratchpad).
  Fayl itibsə, `Artifact` alətinin `read` əməliyyatı ilə bərpa et; dəyişəndə eyni `url` ilə yay.
- Təqdimat: https://claude.ai/artifact/MKsysiX9xa8AEdaKJWYCFF
- Sillabus axını: https://claude.ai/artifact/M91YDdQESZWwmHtPA9vMkB
- Prod hazırlıq siyahısı: `docs/review/prod-readiness-2026-12-06.md`
