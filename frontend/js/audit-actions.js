// The audit log's action codes in words (STAFF-8): the page's badges and its filter. tests/unit/test_audit_actions.py fails when
// the server writes a code that has no line here.
import { t, fmtDate, fmtDateTime } from "./core.js";
import { ROLE_LABEL } from "./shell.js";

export const ACTIONS = {
  login: [t("Giriş"), "b-gray"], consent: [t("Razılıq verildi"), "b-gray"], request_create: [t("Müraciət yaradıldı"), "b-blue"],
  document_issue: [t("Sənəd verildi"), "b-green"], request_complete: [t("Müraciət tamamlandı"), "b-green"], document_revoke: [t("Sənəd ləğv edildi"), "b-red"],
  file_view: [t("Fayla baxış"), "b-amber"], file_preview: [t("Fayl önizləməsi"), "b-amber"],
  read_file: [t("Başqasının faylına baxış"), "b-amber"], read_document: [t("Başqasının sənədinə baxış"), "b-amber"],
  read_request: [t("Başqasının müraciətinə baxış"), "b-amber"], read_risk_profile: [t("Risk profilinə baxış"), "b-amber"], news_publish: [t("Xəbər dərc edildi"), "b-green"],
  news_update: [t("Xəbər yeniləndi"), "b-blue"], news_delete: [t("Xəbər silindi"), "b-red"], quiz_submit: [t("Test göndərildi"), "b-blue"],
  quiz_publish: [t("Test dərc edildi"), "b-green"], ai_generate: [t("AI sual generasiyası"), "b-violet"], material_upload: [t("Material yükləndi"), "b-blue"],
  material_delete: [t("Material silindi"), "b-red"], tutor_settings: [t("Tutor tənzimləmələri"), "b-navy"], ai_settings: [t("AI ayarları dəyişdi"), "b-violet"], settings_update: [t("Tənzimləmələr dəyişdirildi"), "b-navy"],
  certificate_issue: [t("Sertifikat verildi"), "b-green"], syllabus_generate: [t("Sillabus hazırlandı"), "b-violet"], forward_question: [t("Sual müəllimə göndərildi"), "b-blue"],
  support_create: [t("Dəstək sorğusu yaradıldı"), "b-blue"], support_update: [t("Dəstək sorğusu yeniləndi"), "b-navy"], feedback: [t("Rəy bildirildi"), "b-gray"],
  seed: [t("İlkin məlumatlar yaradıldı"), "b-gray"], rooms_linked: [t("Cədvəl otaqlarla əlaqələndirildi"), "b-navy"],
  refused: [t("Rədd edilmiş yazı cəhdi"), "b-red"],             // Task 49 (I-28): a refused write, with the answer in the detail
  account_activated: [t("Hesab aktivləşdirildi"), "b-green"], account_locked: [t("Hesab bloklandı"), "b-red"],
  account_unlocked: [t("Hesabın bloku açıldı"), "b-green"], activation_codes: [t("Aktivləşdirmə kodları yaradıldı"), "b-navy"],
  admin_request: [t("Administrator sorğusu açıldı"), "b-blue"], admin_request_approved: [t("Administrator sorğusu təsdiqləndi"), "b-green"],
  admin_request_cancelled: [t("Administrator sorğusu ləğv edildi"), "b-gray"],
  admin_request_rejected: [t("Administrator sorğusu rədd edildi"), "b-red"],
  admin_request_expired: [t("Administrator sorğusunun vaxtı keçdi"), "b-gray"], ai_mode: [t("AI rejimi dəyişdi"), "b-violet"],
  api_call: [t("API sorğusu"), "b-gray"], api_call_refused: [t("API sorğusu rədd edildi"), "b-red"],
  api_call_revoked: [t("Ləğv edilmiş açarla API sorğusu"), "b-red"], api_key_create: [t("API açarı yaradıldı"), "b-navy"],
  api_key_revoke: [t("API açarı ləğv edildi"), "b-red"], apps_saved: [t("Platforma kartları yadda saxlanıldı"), "b-navy"],
  assignment_archive: [t("Tapşırıq arxivləndi"), "b-gray"], assignment_copy: [t("Tapşırıqlar köçürüldü"), "b-blue"],
  assignment_create: [t("Tapşırıq yaradıldı"), "b-blue"], assignment_delete: [t("Tapşırıq silindi"), "b-red"],
  assignment_edit: [t("Tapşırıq dəyişdirildi"), "b-blue"], assignment_extend: [t("Tapşırığın vaxtı uzadıldı"), "b-amber"],
  assignment_files: [t("Tapşırığın faylları dəyişdi"), "b-blue"], assignment_graded: [t("Tapşırıq qiymətləndirildi"), "b-green"],
  assignment_publish: [t("Tapşırıq dərc edildi"), "b-green"], assignment_remind: [t("Tapşırıq xatırladıldı"), "b-gray"],
  assignment_restore: [t("Tapşırıq bərpa olundu"), "b-blue"], attendance_changed: [t("Davamiyyət dəyişdirildi"), "b-amber"],
  attendance_corrected: [t("Davamiyyətə düzəliş edildi"), "b-amber"], audit_syslog_failed: [t("Audit qeydi syslog serverinə göndərilmədi"), "b-red"],
  calendar_feed: [t("Təqvim abunəliyi yaradıldı"), "b-gray"], classwork_uploads_off: [t("Fayl yükləmə dayandırıldı"), "b-red"],
  classwork_uploads_on: [t("Fayl yükləmə açıldı"), "b-green"], club_decide: [t("Klub təklifinə baxıldı"), "b-blue"],
  club_leave: [t("Klubdan çıxış"), "b-gray"], club_propose: [t("Klub təklif edildi"), "b-blue"],
  club_report: [t("Klub mesajından şikayət edildi"), "b-amber"], club_approve: [t("Klub üzvü qəbul edildi"), "b-green"],
  club_remove: [t("Klub üzvü çıxarıldı"), "b-red"], club_mute: [t("Klub üzvü susduruldu"), "b-amber"],
  club_message_hide: [t("Klub mesajı gizlədildi"), "b-red"], club_message_keep: [t("Klub mesajı saxlanıldı"), "b-gray"],
  content_ai: [t("Tədris materialı üçün AI təklifi"), "b-violet"], content_ai_ack: [t("AI təklifi yoxlanılmış sayıldı"), "b-violet"],
  content_approve: [t("Tədris materialı təsdiqləndi"), "b-green"], content_confirm: [t("Tədris materialının qaralaması yoxlanıldı"), "b-blue"],
  content_copy: [t("Tədris materialı köçürüldü"), "b-blue"], content_create: [t("Tədris materialı yaradıldı"), "b-blue"],
  content_delete: [t("Tədris materialı silindi"), "b-red"], content_draft: [t("Tədris materialının qaralaması hazırlandı"), "b-violet"],
  content_integrity: [t("Tədris materialının bütövlüyü pozulub"), "b-red"], content_link: [t("Tədris materialı tapşırığa bağlandı"), "b-blue"],
  content_meta: [t("Tədris materialının məlumatları dəyişdi"), "b-blue"], content_note: [t("Tədris materialına qeyd yazıldı"), "b-amber"],
  content_note_resolved: [t("Tədris materialının qeydi bağlandı"), "b-green"], content_publish: [t("Tədris materialı dərc edildi"), "b-green"],
  content_questions: [t("Tədris materialından suallar yaradıldı"), "b-violet"], content_quote: [t("Tədris materialına sitat əlavə edildi"), "b-blue"],
  content_restore: [t("Tədris materialının əvvəlki versiyası bərpa olundu"), "b-blue"],
  content_retract: [t("Tədris materialı dərcdən çıxarıldı"), "b-red"], content_return: [t("Tədris materialı geri qaytarıldı"), "b-amber"],
  content_self_approve: [t("Müəllif öz tədris materialını təsdiqlədi"), "b-amber"],
  content_submit: [t("Tədris materialı təsdiqə göndərildi"), "b-blue"],
  content_syllabus: [t("Tədris materialı sillabusla uyğunlaşdırıldı"), "b-blue"], content_upload: [t("Tədris materialına fayl yükləndi"), "b-blue"],
  content_withdraw: [t("Tədris materialı təsdiqdən geri götürüldü"), "b-gray"], correction_applied: [t("Bal düzəlişi tətbiq olundu"), "b-green"],
  correction_cancelled: [t("Bal düzəlişi ləğv edildi"), "b-gray"], correction_expired: [t("Bal düzəlişi sorğusunun vaxtı keçdi"), "b-gray"],
  correction_office_ok: [t("Bal düzəlişini dekanlıq təsdiqlədi"), "b-blue"], correction_rejected: [t("Bal düzəlişi rədd edildi"), "b-red"],
  correction_requested: [t("Bal düzəlişi soruşuldu"), "b-amber"], correction_stale: [t("Bal düzəlişi sorğusu köhnəlib"), "b-gray"],
  directory_activate: [t("Struktur yazısı aktiv edildi"), "b-green"], directory_create: [t("Struktur yazısı yaradıldı"), "b-blue"],
  directory_deactivate: [t("Struktur yazısı deaktiv edildi"), "b-red"], directory_update: [t("Struktur yazısı dəyişdirildi"), "b-blue"],
  enrollment_create: [t("Tələbə fənnə yazıldı"), "b-blue"], enrollment_end: [t("Tələbə fəndən çıxarıldı"), "b-amber"],
  exam_closed: [t("İmtahan bağlandı"), "b-navy"], exam_created: [t("İmtahan yaradıldı"), "b-blue"],
  exam_exception: [t("İmtahana istisna qaydasında buraxılış"), "b-amber"], exam_opened: [t("İmtahan açıldı"), "b-green"],
  exam_proctors: [t("İmtahan nəzarətçiləri təyin edildi"), "b-blue"], exam_question_changed: [t("İmtahan sualı dəyişdirildi"), "b-amber"],
  exam_question_deleted: [t("İmtahan sualı silindi"), "b-red"], exam_released: [t("İmtahan nəticələri açıqlandı"), "b-green"],
  exam_root_mailed: [t("İmtahan jurnalının kökü göndərildi"), "b-gray"], exam_root_not_mailed: [t("İmtahan jurnalının kökü göndərilmədi"), "b-red"],
  exam_score_regraded: [t("İmtahan balı yenidən qiymətləndirildi"), "b-amber"],
  exam_statement_closed: [t("İmtahan-qiymət cədvəli bağlandı"), "b-navy"], exam_extend: [t("İmtahan vaxtı uzadıldı"), "b-amber"],
  exam_pause: [t("Tələbənin imtahanı dayandırıldı"), "b-amber"], exam_resume: [t("Tələbənin imtahanı davam etdirildi"), "b-blue"],
  exam_end: [t("Tələbənin imtahanını nəzarətçi bitirdi"), "b-red"], exam_reopen: [t("Tələbənin imtahanı yenidən açıldı"), "b-amber"],
  exam_unlock: [t("İmtahandan əvvəl tələbənin hesabı açıldı"), "b-blue"], export: [t("Məlumat ixracı"), "b-navy"],
  grades_changed: [t("Dərc olunmuş ballar dəyişdirildi"), "b-amber"], grades_published: [t("Ballar jurnalda dərc edildi"), "b-green"],
  group_monitor: [t("Qrupun starostası təyin edildi"), "b-navy"], history_reconciled: [t("Keçmiş semestrin balları uzlaşdırıldı"), "b-navy"],
  import: [t("Fayldan idxal edildi"), "b-navy"], import_department: [t("İdxalda kafedra seçildi"), "b-navy"],
  import_forced: [t("Açıq imtahan zamanı məcburi idxal"), "b-red"], import_overwrite: [t("İdxal mövcud məlumatı əvəz etdi"), "b-amber"],
  import_published_overwrite: [t("İdxal dərc olunmuş balı əvəz etdi"), "b-red"], integrity_ack: [t("Bütövlük xəbərdarlığı qəbul edildi"), "b-green"],
  integrity_root_undelivered: [t("Dəftərin kökü çatdırılmadı"), "b-red"], kb_save: [t("Bilik bazası məqaləsi yadda saxlanıldı"), "b-blue"],
  lesson_cancel: [t("Dərs ləğv edildi"), "b-red"], lesson_move: [t("Dərs köçürüldü"), "b-amber"],
  lesson_substitute: [t("Əvəzedici müəllim təyin edildi"), "b-amber"], lessons_made: [t("Semestrin dərsləri yaradıldı"), "b-navy"],
  login_blocked: [t("Giriş müvəqqəti bağlandı"), "b-red"], login_denied: [t("Uğursuz giriş"), "b-red"],
  messaging_decision: [t("Mesaj şikayəti üzrə qərar"), "b-amber"], messaging_extract: [t("Mesajlar hadisə üçün çıxarıldı"), "b-red"],
  messaging_incident: [t("Mesaj hadisəsi açıldı"), "b-red"], messaging_review: [t("Şikayət olunan mesaja baxış"), "b-amber"],
  mfa_cancelled: [t("İkinci addımın qoşulması yarımçıq qaldı"), "b-gray"], mfa_disabled: [t("İkinci addım söndürüldü"), "b-red"],
  mfa_enabled: [t("İkinci addım qoşuldu"), "b-green"], mfa_passed: [t("İkinci addımdan keçildi"), "b-gray"],
  mfa_reset: [t("İkinci addım sıfırlandı"), "b-amber"], office_book: [t("Qəbula yazılma"), "b-blue"],
  office_cancel: [t("Qəbula yazılma ləğv edildi"), "b-gray"], office_day_close: [t("Qəbul günü bağlandı"), "b-amber"],
  office_day_reopen: [t("Qəbul günü yenidən açıldı"), "b-blue"], office_hours_add: [t("Qəbul saatı əlavə edildi"), "b-blue"],
  office_hours_drop: [t("Qəbul saatı silindi"), "b-red"], opening_corrected: [t("Açılış saatları düzəldildi"), "b-amber"],
  order_entered: [t("Əmr reyestrə yazıldı"), "b-navy"], password_changed: [t("Parol dəyişdirildi"), "b-blue"],
  password_link_failed: [t("Parolun bərpası keçidi açılmadı"), "b-red"],
  password_link_spent: [t("Parolun bərpası keçidindən istifadə edildi"), "b-gray"], password_reset: [t("Parol sıfırlandı"), "b-amber"],
  post_create: [t("Sinifdə elan yazıldı"), "b-blue"], post_delete: [t("Sinif elanı silindi"), "b-red"],
  post_edit: [t("Sinif elanı dəyişdirildi"), "b-blue"], privacy_erase_rejected: [t("Məlumatların silinməsi rədd edildi"), "b-red"],
  privacy_erase_request: [t("Məlumatların silinməsi soruşuldu"), "b-amber"], privacy_erased: [t("Şəxsi məlumatlar silindi"), "b-navy"],
  privacy_export: [t("Şəxsi məlumatlar ixrac edildi"), "b-navy"], push_disabled: [t("Push bildirişləri söndürüldü"), "b-gray"],
  push_dropped: [t("Push abunəliyi silindi"), "b-gray"], push_enabled: [t("Push bildirişləri qoşuldu"), "b-blue"],
  push_key_changed: [t("Push açarı dəyişdi"), "b-amber"], push_subscribe: [t("Cihaz push bildirişlərinə yazıldı"), "b-blue"],
  push_test: [t("Sınaq push bildirişi göndərildi"), "b-gray"], push_unsubscribe: [t("Cihaz push bildirişlərindən çıxarıldı"), "b-gray"],
  qa_accept: [t("Forumda cavab qəbul edildi"), "b-green"], qa_faq: [t("Forum sualı tez-tez verilən suallara əlavə edildi"), "b-blue"],
  qa_moderate: [t("Forumda moderasiya"), "b-amber"], qa_report: [t("Forumda şikayət"), "b-amber"], qa_topic: [t("Forumda sual verildi"), "b-blue"],
  radar_plan: [t("Dəstək planı yaradıldı"), "b-violet"], radar_plan_completed: [t("Dəstək planı tamamlandı"), "b-green"],
  radar_plan_cancelled: [t("Dəstək planı ləğv edildi"), "b-gray"], radar_step: [t("Dəstək planının addımı qeyd edildi"), "b-violet"],
  read_audit: [t("Audit jurnalına baxış"), "b-amber"], read_class_list: [t("Sinif siyahısına baxış"), "b-amber"], read_risk_list: [t("Radar siyahısına baxış"), "b-amber"], read_request_list: [t("Müraciətlər növbəsinə baxış"), "b-amber"],
  read_ledger: [t("Başqasının qiymət dəftərinə baxış"), "b-amber"], read_student_status: [t("Tələbənin statusuna baxış"), "b-amber"],
  read_submission: [t("Tələbənin işinə baxış"), "b-amber"], read_thread: [t("Tələbə ilə yazışmaya baxış"), "b-amber"],
  registry_sealed: [t("Köhnə sənədlər və sillabuslar imzalandı"), "b-navy"],
  request_type_close: [t("E-xidmət bağlandı"), "b-red"], request_type_open: [t("E-xidmət açıldı"), "b-green"],
  role_granted: [t("Rol verildi"), "b-navy"], role_revoked: [t("Rol geri alındı"), "b-red"], role_switched: [t("Rol dəyişdirildi"), "b-gray"],
  scheme_approved: [t("Qiymətləndirmə sxemi təsdiqləndi"), "b-green"], scheme_proposed: [t("Qiymətləndirmə sxemi təklif edildi"), "b-amber"],
  scheme_rejected: [t("Qiymətləndirmə sxemi rədd edildi"), "b-red"], session_anomaly: [t("Şübhəli sessiya"), "b-red"],
  session_ended: [t("Sessiya bitirildi"), "b-gray"], sessions_ended: [t("Digər sessiyalar bitirildi"), "b-amber"],
  settings_change: [t("Universitet parametrləri dəyişdirildi"), "b-navy"], sso_linked: [t("Universitet hesabı əlaqələndirildi"), "b-navy"],
  sso_not_found: [t("Universitet hesabı portalda tapılmadı"), "b-red"], sso_refused: [t("Universitet hesabı ilə giriş rədd edildi"), "b-red"],
  sso_unlinked: [t("Universitet hesabı ayrıldı"), "b-amber"], statement_closed: [t("Cədvəl bağlandı"), "b-navy"],
  statement_retake: [t("Təkrar imtahan vərəqi açıldı"), "b-amber"], statement_returned: [t("Cədvəl geri qaytarıldı"), "b-amber"],
  statement_submitted: [t("Cədvəl təhvil verildi"), "b-blue"], status_admission: [t("Tələbə qəbul edildi"), "b-navy"],
  status_group_change: [t("Tələbənin qrupu dəyişdi"), "b-navy"], status_transfer_in: [t("Tələbə köçürülərək gəldi"), "b-navy"],
  status_transfer_out: [t("Tələbə başqa yerə köçürüldü"), "b-navy"], status_academic_leave: [t("Tələbəyə akademik məzuniyyət verildi"), "b-navy"],
  status_expulsion: [t("Tələbə xaric edildi"), "b-red"], status_reinstatement: [t("Tələbə bərpa olundu"), "b-navy"],
  status_graduation: [t("Tələbə məzun oldu"), "b-green"], status_reported: [t("Status dəyişikliyi dövlət sisteminə daxil edildi"), "b-gray"],
  step_up: [t("Əməliyyat ikinci addımla təsdiqləndi"), "b-gray"], step_up_asked: [t("Əməliyyat üçün ikinci addım soruşuldu"), "b-gray"],
  step_up_locked: [t("İkinci addım bağlandı: çox yanlış kod"), "b-red"], syllabus_submit: [t("Sillabus təsdiqə göndərildi"), "b-blue"],
  syllabus_approve: [t("Sillabus təsdiqləndi"), "b-green"], syllabus_publish: [t("Sillabus dərc edildi"), "b-green"],
  syllabus_return: [t("Sillabus geri qaytarıldı"), "b-amber"], syllabus_copied: [t("Sillabus köçürüldü"), "b-blue"],
  syllabus_draft_needs_content: [t("Sillabus layihəsi üçün məzmun yoxdur"), "b-amber"],
  syllabus_draft_refused: [t("Sillabus layihəsi qəbul edilmədi"), "b-red"], syllabus_drafted: [t("Sillabus layihəsi hazırlandı"), "b-violet"],
  syllabus_drafts_queued: [t("Sillabus layihələri növbəyə qoyuldu"), "b-violet"], syllabus_integrity: [t("Sillabusun bütövlüyü pozulub"), "b-red"],
  syllabus_note: [t("Sillabusa qeyd yazıldı"), "b-amber"], syllabus_note_resolved: [t("Sillabusun qeydi bağlandı"), "b-green"],
  syllabus_outcome_map: [t("Təlim nəticələrinin uyğunluğu dəyişdi"), "b-blue"],
  syllabus_publish_override: [t("Bal olan fənnin sillabusu icazə ilə dərc edildi"), "b-red"],
  syllabus_saved: [t("Sillabus yadda saxlanıldı"), "b-blue"], syllabus_sealed: [t("Sillabus möhürləndi"), "b-navy"],
  syllabus_self_approve: [t("Müəllif öz sillabusunu təsdiqlədi"), "b-amber"],
  syllabus_withdrawn_superseded: [t("Sillabusun köhnə versiyası geri götürüldü"), "b-gray"], temp_password: [t("Müvəqqəti parol verildi"), "b-amber"],
  term_closed: [t("Semestr bağlandı"), "b-navy"], timetable_create: [t("Cədvəl sətri əlavə edildi"), "b-blue"],
  timetable_deactivate: [t("Cədvəl sətri deaktiv edildi"), "b-red"], timetable_publish: [t("Dərs cədvəli dərc edildi"), "b-green"],
  timetable_update: [t("Cədvəl sətri dəyişdirildi"), "b-blue"], tt_availability: [t("Müəllimin məşğulluq vaxtları dəyişdi"), "b-blue"],
  totp_sealed: [t("İkinci addımın açarları şifrələndi"), "b-navy"],
  tt_availability_confirm: [t("Məşğulluq vaxtları təsdiqə göndərildi"), "b-blue"],
  tt_availability_decide: [t("Məşğulluq vaxtlarına dekanlıq baxdı"), "b-green"],
  tt_availability_pending: [t("Məşğulluq vaxtları xatırladıldı"), "b-amber"],
  tt_availability_reopen: [t("Məşğulluq vaxtları yenidən açıldı"), "b-amber"], tt_groups: [t("Cədvəl üçün qrup məlumatları dəyişdi"), "b-blue"],
  tt_lock: [t("Cədvəldə dərs kilidləndi"), "b-navy"], tt_move: [t("Cədvəl qurucusunda dərs köçürüldü"), "b-blue"],
  tt_needs: [t("Dərsin cədvəl tələbləri dəyişdi"), "b-blue"], tt_plan: [t("Semestrin cədvəl planı dəyişdi"), "b-navy"],
  tt_publish_requested: [t("Cədvəlin dərci başladıldı"), "b-blue"], tt_replay: [t("Cədvəl hesablaması təkrar yoxlanıldı"), "b-navy"],
  tt_run: [t("Cədvəl hesablaması başladıldı"), "b-navy"], tt_run_cancel: [t("Cədvəl hesablaması dayandırıldı"), "b-gray"],
  tt_settings: [t("Cədvəl qurucusunun parametrləri dəyişdi"), "b-navy"], webhook_create: [t("Webhook yaradıldı"), "b-navy"],
  webhook_deactivate: [t("Webhook deaktiv edildi"), "b-red"], work_returned: [t("İş tələbəyə qaytarıldı"), "b-green"],
  work_revision: [t("İş yenidən işləməyə qaytarıldı"), "b-amber"], work_submitted: [t("İş göndərildi"), "b-blue"],
};

// What an act was done to: the «Obyekt» column and its filter. A refused write names its API section instead.
export const ENTITIES = {
  user: t("İstifadəçi"), users: t("İstifadəçi"), session: t("Sessiya"), course: t("Fənn"), courses: t("Fənn"), academy: t("AI Akademiya"), settings: t("Tənzimləmələr"),
  quiz: t("Test"), material: t("Material"), question: t("Sual"), news: t("Xəbər"), student: t("Tələbə"), intervention: t("Dəstək planı"),
  request_type: t("Müraciət növü"), request: t("Müraciət"), document: t("Sənəd"), ticket: t("Dəstək sorğusu"), feedback: t("Rəy"), system: t("Sistem"),
  kb: t("Bilik bazası"), assignment: t("Tapşırıq"), submission: t("Təhvil verilmiş iş"), push: t("Push bildirişləri"), push_subscription: t("Push bildirişləri"),
  club: t("Klub"), club_message: t("Klub mesajı"), content_doc: t("Tədris sənədi"), file: t("Fayl"), units: t("Tədris vahidi"), teaching_unit: t("Tədris vahidi"),
  classes: t("Tədris vahidi"), unit_teachers: t("Tədris vahidi"), teaching_load: t("Tədris yükü"), "teaching-load": t("Tədris yükü"), study_group: t("Qrup"), groups: t("Qrup"),
  exam: t("İmtahan"), timetable: t("Dərs cədvəli"), tt_version: t("Cədvəl versiyası"), privacy_request: t("Məxfilik sorğusu"), admin_request: t("Administrator sorğusu"),
  student_status_event: t("Status əmri"), status_events: t("Status əmri"), "status-events": t("Status əmri"), "status-changes": t("Status əmri"), student_status: t("Status əmri"),
  faculty: t("Fakültə"), faculties: t("Fakültə"), orgs: t("Fakültə və kafedralar"), departments: t("Kafedra"), specialties: t("İxtisas"), terms: t("Semestr"), term: t("Semestr"),
  buildings: t("Korpus"), rooms: t("Otaq"), enrollments: t("Fənn qeydiyyatı"), grades: t("Qiymətlər"), results: t("Yekun qiymətlər"), attendance: t("Davamiyyət"),
  attendance_opening: t("Açılış saatları"), "attendance-opening": t("Açılış saatları"), oneroster: t("OneRoster ixracı"), registry: t("Reyestr"), api_token: t("API açarı"),
  webhook: t("Webhook"), audit: t("Audit jurnalı"), integrity_alert: t("Bütövlük xəbərdarlığı"), integrity_roots: t("Dəftərin kökləri"), academic_order: t("Əmr"),
  grade_correction: t("Qiymət düzəlişi"), lesson: t("Dərs"), message_report: t("Mesaj şikayəti"), office_hours: t("Qəbul saatları"), office_booking: t("Qəbula yazılma"),
  topic: t("Sual-cavab mövzusu"), report: t("Forum şikayəti"), class_list: t("Sinif siyahısı"), ledger: t("Qiymət dəftəri"), risk_profile: t("Risk profili"), risk_list: t("Radar siyahısı"), request_list: t("Müraciətlər növbəsi"), thread: t("Şəxsi şərhlər"),
  journal: t("Jurnal"), exams: t("İmtahan"), academic: t("Tədris hissəsi"), integrity: t("Bütövlük"), admin: t("İdarəetmə"), directory: t("Struktur və reyestr"),
  syllabi: t("Sillabus"), syllabus: t("Sillabus"), lessons: t("Dərs"), submissions: t("Təhvil verilmiş iş"), assignments: t("Tapşırıq"), integration: t("İnteqrasiya"),
  messaging: t("Mesajlar"), planner: t("Mənim həftəm"), "teaching-docs": t("Tədris sənədi"),
};
export const entityLabel = (e) => ENTITIES[e] || e || "—";

// the codes and field names a detail is written with; whatever is not here is shown as it was written
const WORDS = {
  code: t("Kod"), name: t("Ad"), name_en: t("İngiliscə adı"), years: t("Təhsil müddəti (il)"), years_extramural: t("Qiyabi təhsil müddəti (il)"), year: t("Qəbul ili"),
  faculty_id: t("Fakültə"), department_id: t("Kafedra"), specialty_id: t("İxtisas"), degree: t("Dərəcə"), study_form: t("Təhsil forması"), full: t("Əyani"), extramural: t("Qiyabi"),
  bachelor: t("Bakalavriat"), master: t("Magistratura"), phd: t("Doktorantura"), teaching_start: t("Tədrisin başlanğıcı"), teaching_end: t("Tədrisin sonu"),
  exam_start: t("Sessiyanın başlanğıcı"), exam_end: t("Sessiyanın sonu"), username: t("İstifadəçi adı"), full_name: t("Ad, soyad"), role: t("Rol"), group_id: t("Qrup"),
  group: t("qrup"), groups: t("Qruplar"), student_no: t("Tələbə bileti №"), email: t("E-poçt"), teacher_id: t("Müəllim"), credits: t("Kredit"), term_id: t("Semestr"),
  course_id: t("Fənn"), kind: t("Növ"), subgroup: t("Yarımqrup"), address: t("Ünvan"), building_id: t("Korpus"), number: t("Nömrə"), floor: t("Mərtəbə"), capacity: t("Tutum"),
  accessible: t("Əlçatan"), schedulable: t("Cədvəl qurucusu üçün açıqdır"), dedicated: t("Yalnız siyahıdakı vahidlər üçün"), status: t("Status"), patronymic: t("Ata adı"),
  lecture: t("Mühazirə"), seminar: t("Məşğələ"), lab: t("Laboratoriya"), room: t("Otaq"), room_id: t("Otaq"), weekday: t("Həftənin günü"), weeks: t("Həftələr"), week: t("Həftə"),
  start: t("Başlanğıc"), end: t("Son"), day: t("Gün"), hours: t("Saat"),
  due_at: t("Son tarix"), late_rule: t("Gecikmə qaydası"), refuse: t("qəbul olunmur"), mark: t("qəbul olunur"), max_score: t("Maksimum bal"), component: t("Komponent"),
  exam: t("İmtahan"), attendance: t("Davamiyyət"), final: t("Yekun qiymət"), targets: t("Kimə"), rubric: t("Rubrika"), publish_at: t("Dərc vaxtı"), text: t("Mətn"), title: t("Başlıq"),
  scheduled: t("planlaşdırılmış"), handed_in: t("təhvil verib"), closed: t("bağlanıb"), open: t("Açıq"), queue: t("növbə"), recent: t("bu yaxınlarda xatırladılıb"), all: t("Hamısı"), moved: t("köçürüldü"),
  approved: t("təsdiqləndi"), rejected: t("rədd edildi"), returned: t("qaytarıldı"), confirmed: t("təsdiqləndi"), reopened: t("yenidən açıldı"), draft: t("qaralama"),
  published: t("dərc olunub"), archived: t("arxivdə"), retracted: t("geri götürülüb"), present: t("iştirak edib"), absent: t("qayıb"), late: t("gecikib"), excused: t("üzrlü"),
  on: t("yandırılıb"), off: t("söndürülüb"), true: t("bəli"), false: t("xeyr"), None: "—", "-": "—", done: t("yerinə yetirildi"), undo: t("geri alındı"),
  new: t("yeni"), revoked: t("ləğv edildi"), extra_on: t("əlavə hadisələr yandırılıb"), extra_off: t("əlavə hadisələr söndürülüb"), hide: t("gizlədildi"), keep: t("saxlanıldı"),
  locked: t("kilidləndi"), unlocked: t("kilidi açıldı"), same: t("eynidir"), differs: t("fərqlidir"), until: t("tarixədək"), user: t("istifadəçi"), student: t("tələbə"),
  course: t("fənn"), club: t("klub"), topic: t("mövzu"), reply: t("cavab"), post: t("elan"), material: t("material"), note: t("qeyd"), assignment: t("tapşırıq"), run: t("hesablama"),
  sha256: "sha256", protocol: t("protokol"), reason: t("səbəb"), skipped: t("ötürülüb"), sources: t("mənbələr"), students: t("tələbələr"), limit: t("hədd"), grading: t("qiymətləndirmə sxemi"),
  scope: t("əhatə"), file: t("fayl"), cancelled: t("ləğv edildi"), expired: t("vaxtı bitdi"), link: t("link"), assistant: t("köməkçi"), seq: t("sıra №"), tiles: t("kart"),
  precheck: t("ilkin yoxlama"), solve: t("hesablama"), check: t("yoxlama"), repair: t("təmir"), publish: t("dərc"), sahibi: t("sahibi"), xana: t("xana"), sual: t("sual"),
  parol: t("parol"), sso: t("universitet hesabı (SSO)"), "aktivləşdirmə": t("aktivləşdirmə kodu"), imtahan: t("imtahan"), "demo rol": t("demo rol"), totp: t("ikinci addımın kodu"), recovery: t("bərpa kodu"),
  "yanlış giriş kodu": t("yanlış giriş kodu"), syllabus: t("Sillabus"), messaging: t("Mesajlar"), planner: t("Tələbə planlayıcısı"), timetable: t("Dərs cədvəli"), university: t("Universitet"),
  sessions: t("Sessiyalar"), retention: t("Saxlama müddətləri"), activation: t("Aktivləşdirmə kodları"), registry: t("Reyestr"),
  daily_messages: t("Gündəlik mesaj limiti"), pii_masking: t("Fərdi məlumatların maskalanması"), socratic_default: t("Sokratik rejim (susmaya görə)"), retention_days: t("Saxlama müddəti (gün)"),
  hours_per_credit: t("Bir kreditin saatı"), min_outcomes: t("Ən az təlim nəticəsi"), min_literature: t("Ən az ədəbiyyat"), enabled: t("yandırılıb"), student_dm: t("Tələbə yazışma başlada bilər"),
  read_receipts: t("Oxundu işarəsi"), edit_minutes: t("Düzəliş müddəti (dəq)"), notices: t("Bildirişlər"), model: t("Model"), llm_enabled: t("Model yandırılıb"),
  course_daily: t("Bir fənn üzrə tələbənin gündəlik sualı"), teacher_daily: t("Müəllimin gündəlik model çağırışı"), monthly_budget: t("Aylıq büdcə, AZN"), monthly_tokens: t("Aylıq token həddi"),
  daily_share: t("Bir günün payı, %"), price_in: t("Qiymət: 1 mln giriş tokeni, AZN"), price_out: t("Qiymət: 1 mln çıxış tokeni, AZN"), max_tokens: t("Cavabın ən çox tokeni"),
  temp_password: t("Parolun bərpası"), mfa_reset: t("İkinci addımın sıfırlanması"), sso_link: t("Universitet hesabının (SSO) bağlanması"), sso_settings: t("Vahid giriş (SSO) ayarlarının dəyişməsi"),
  role_change: t("Əsas rolun dəyişməsi"), email_change: t("E-poçt ünvanının dəyişməsi"), dept_change: t("Kafedranın dəyişməsi"), reactivate: t("Hesabın yenidən aktivləşdirilməsi"),
  role_grant: t("Rolun verilməsi"), second_admin_required: t("ikinci administrator tələb olunur"), statement_closed: t("cədvəl bağlanıb"), faculty: t("fakültə"), department: t("kafedra"),
};
const ID = /^[0-9a-f]{32,}$/, WHEN = /^\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d)?)?$/;

const realDay = (s) => !Number.isNaN(Date.parse(s.replace(" ", "T"))) && new Date(Date.parse(s.slice(0, 10)) || 0).toISOString().startsWith(s.slice(0, 10));

function atom(x) {
  const s = x.trim();
  if (Object.hasOwn(WORDS, s)) return WORDS[s];
  if (WHEN.test(s) && realDay(s)) return s.length > 10 ? fmtDateTime(s) : fmtDate(s);
  if (ID.test(s)) return `${s.slice(0, 12)}…`;
  if (/^#\d+$/.test(s)) return `№ ${s.slice(1)}`;
  if (/^#(open|done|all|queue)$/.test(s)) return WORDS[s.slice(1)];      // a read of the request queue: no number
  if (/^v\d+$/.test(s)) return t("versiya {n}", { n: s.slice(1) });
  return s;
}
// «#12 approved», «v2 published», «student #5», «handed_in 3»: codes and numbers only
const coded = (s) => /[#\d]/.test(s) && s.split(" ").every((w) => /^(#(\d+|open|done|all|queue)|v\d+|\d+|[0-9a-f]{32,})$/.test(w) || Object.hasOwn(WORDS, w) || WHEN.test(w));
const say = (s) => (coded(s) ? s.split(" ").map(atom).join(" ") : atom(s));

const role = (s) => (Object.hasOwn(ROLE_LABEL, s) ? ROLE_LABEL[s] : "");

function part(s) {
  if (s[0] === "{") {                        // settings are stored as JSON: {name: value}, or {name: [old, new]}
    try {
      return Object.entries(JSON.parse(s)).map(([k, v]) => `${atom(k)}: ${Array.isArray(v) && v.length === 2 ? v.map((x) => atom(String(x))).join(" → ") : atom(typeof v === "object" ? JSON.stringify(v) : String(v))}`).join(", ");
    } catch { return s; }
  }
  const i = s.indexOf(": ");
  return i > 0 && (Object.hasOwn(WORDS, s.slice(0, i)) || coded(s.slice(0, i))) ? `${say(s.slice(0, i))}: ${role(s.slice(i + 2)) || say(s.slice(i + 2))}` : say(s);
}

// The acts whose detail holds a title, a reason, a note or a file's name as a person typed it: only a number, a date and a
// change («a → b») of it are read in words, or a test named «lab 1» would be renamed (tests/unit/test_audit_actions.py)
export const TYPED = /^(exam_(created|exception|extend|pause|resume|end|reopen|unlock|score_regraded)|quiz_(submit|publish)|material_(upload|delete)|news_(publish|update)|document_revoke|assignment_(create|copy|delete|publish|restore|archive|graded)|club_propose|account_unlocked|mfa_reset|api_key_create|correction_rejected|scheme_rejected|statement_returned|lesson_(substitute|cancel)|opening_corrected|grades_changed|attendance_(corrected|changed)|messaging_(review|extract)|syllabus_(submit|approve|publish|return|publish_override)|tt_publish_requested|import(_forced|_department|_published_overwrite)?)$/;
const SIGN = /^(#\d+|v\d+|\d{4}-\d\d-\d\d.*)$/;

// An entry's detail as a person reads it. The CSV keeps the stored text. A role's code is read only where a role was given
// or taken: elsewhere the word may be a user name («admin», «office»).
export function detailWords(detail, action = "") {
  if (!detail) return "—";
  if (/^(quiz|material|news)_/.test(action)) return String(detail);
  const typed = TYPED.test(action);
  return String(detail).split(" · ").map((seg, n) => {
    if (n && /^role_(granted|revoked)$/.test(action) && role(seg)) return role(seg);
    if (typed && seg.startsWith("reason: ")) return `${WORDS.reason}: ${seg.slice(8)}`;
    if (typed && !SIGN.test(seg) && !seg.includes(" → ")) return seg;
    if (/^\{.*\}( → \{.*\})?$/.test(seg)) return seg.split(" → ").map(part).join(" → ");
    const items = seg.split(", ");
    return (items.every((x) => /^[a-z_]+: /.test(x)) ? items : [seg])
      .map((x) => x.split(" → ").map((y) => ((x.includes(" → ") && role(y)) || part(y))).join(" → ")).join(", ");
  }).join(" · ");
}
