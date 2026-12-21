"""The integrity screens' language review (Task 49 review: LA-1 to LA-11): a key shared by two senses is split, a count
has its plural forms, a role or a scope is named and never shown as its code, an ordinal is never a fixed suffix, a date
follows the reader's language and a proposed rule is shown by the settings page's labels, not as its JSON."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
JS = ROOT / "frontend" / "js"
UI = {lg: json.loads((ROOT / "frontend" / "locales" / f"{lg}.json").read_text(encoding="utf-8")) for lg in ("en", "ru")}
SERVER = json.loads((ROOT / "backend" / "zeka" / "core" / "locales" / "en.json").read_text(encoding="utf-8"))


def src(js: str) -> str:
    return (JS / js).read_text(encoding="utf-8")


# (file, key it must use there, en, ru): the place the review read wrongly
SPLIT = [
    ("records.js", "Sorğu verilib", "Requested", "Запрошено"),                                       # LA-1: a correction's status
    ("admin-requests.js", "Sorğu", "Request", "Запрос"),                                             # LA-1: the request's column
    ("journal.js", "Vəziyyət", "Status", "Статус"),                                                  # LA-2: not «Timetable»
    ("admin-directory.js", "Əhatə dairəsi", "Scope", "Область действия"),                           # LA-3: not «Period covered»
    ("admin-directory.js", "Universitet hesabını bağla", "Link the university account", "Привязать университетскую учётную запись"),   # LA-4
    ("admin-directory.js", "Hesabın kilidini aç", "Unlock the account", "Разблокировать учётную запись"),   # LA-5: not «Открепить»
    ("records.js", "Qüvvəyə minir: {term}", "Takes effect: {term}", "Вступает в силу: {term}"),     # LA-6
    ("integrity.js", "Düzəlişin tətbiqi", "Applying the correction", "Применение исправления"),     # LA-7
    ("integrity.js", "Ehtiyat nüsxədən bərpa", "Restore from a backup", "Восстановление из резервной копии"),
    ("exams.js", "Cədvəlin sənədi", "Statement document", "Документ ведомости"),
]


def test_each_screen_uses_its_own_key_and_reads_right_in_english_and_russian():
    for js, key, en, ru in SPLIT:
        assert f't("{key}"' in src(js), (js, key)
        assert (UI["en"][key], UI["ru"][key]) == (en, ru), key


def test_no_screen_uses_the_shared_key_of_another_sense():
    assert 't("Bağla")' not in src("admin-directory.js") and 't("Kilidi aç")' not in src("admin-directory.js")
    assert 't("Əhatə")' not in src("admin-directory.js") and 't("Cədvəl")' not in src("journal.js")
    assert 'correct: t("Düzəliş")' not in src("integrity.js") and 'restore: t("Bərpa")' not in src("integrity.js")


def test_a_count_of_the_integrity_screens_has_its_plural_forms():
    """LA-8 (BRIEF rule 2): «1 mismatch», never «1 mismatches»."""
    for key in ("{n} uyğunsuzluq", "{n} hadisə", "{n} tələbənin qeydi"):
        assert set(UI["en"][key]) == {"one", "other"}, key
    assert set(SERVER["Bütövlük xəbərdarlıqları: e-poçtla göndərilməyən daha {n} xəbərdarlıq"]) == {"one", "other"}


def test_an_attempt_a_role_a_scope_a_date_and_a_proposed_rule_are_shown_as_people_read_them():
    records = src("records.js")
    assert "-ci cəhd" not in records, "LA-9: «3-ci cəhd» breaks the vowel harmony"
    assert "JSON.stringify(x.value" not in records and "semestrindən" not in records, "LA-6"
    assert ".slice(0, 10)" not in records.replace("String(s).slice(0, 10)", "") and 'replace("T", " ")' not in records, "LA-11"
    assert "semestrindən" not in src("admin-settings.js")
    assert "${x.role}" not in src("staff.js") and "${x.actor_role" not in src("integrity.js"), "LA-10"
    assert "${g.scope_type} #" not in src("admin-directory.js") and "${p.scope_type} #" not in src("admin-requests.js")
