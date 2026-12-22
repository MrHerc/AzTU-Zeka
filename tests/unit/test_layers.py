"""Layer rules of backend/zeka (SPEC.md, Project Structure).

core/   platform: may not import legacy/ or modules/.
modules/<id>/domain.py   rules only: no I/O, no HTTP, no database.
"""
import ast
from pathlib import Path

ZEKA = Path(__file__).resolve().parents[2] / "backend" / "zeka"
FORBIDDEN_IN_DOMAIN = ("sqlite3", "zeka.core.web", "zeka.core.db", "zeka.legacy", "http", "urllib", "socket")


def _imports(path: Path) -> list[str]:
    """Absolute module names a file imports; relative imports are resolved against its package."""
    pkg = path.relative_to(ZEKA.parent).with_suffix("").parts[:-1]
    out = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = list(pkg[: len(pkg) - node.level + 1]) if node.level else []
            mod = ".".join(base + ([node.module] if node.module else []))
            out += [mod] + [f"{mod}.{a.name}" for a in node.names]
    return out


def test_core_does_not_import_legacy_or_modules():
    bad = {str(f.relative_to(ZEKA)): m for f in (ZEKA / "core").rglob("*.py") for m in _imports(f)
           if m.startswith(("zeka.legacy", "zeka.modules"))}
    assert not bad, bad


def test_domain_files_have_no_io():
    """Rules and the timetable solver (Task 48) are pure: no database, no network, no clock (the solver takes one)."""
    solver = ZEKA / "modules" / "timetable" / "solver.py"
    # a whole module name or its children: zeka.core.webpush (pure, Task 50) is not zeka.core.web
    bad = {str(f.relative_to(ZEKA)): m for f in [*ZEKA.glob("modules/*/domain.py"), solver] for m in _imports(f)
           if m == "sqlite3" or any(m == x or m.startswith(x + ".") for x in FORBIDDEN_IN_DOMAIN)}
    clock = [m for m in _imports(solver) if m.split(".")[0] in ("time", "datetime", "os") or m.endswith((".repo", ".service"))]
    if clock:
        bad["solver"] = ", ".join(clock)
    assert not bad, bad


def test_sql_lives_only_in_repo_files():
    """SPEC.md: a module's SQL is in its repo.py (Checkpoint C, R10); the timetable builder's service too (Task 48), and the
    syllabus's frameworks service (Task 24)."""
    sql = ("SELECT ", "INSERT ", "UPDATE ", "DELETE ")
    bad = [str(f.relative_to(ZEKA)) for f in ZEKA.glob("modules/*/*.py")
           if f.name in ("service.py", "routes.py", "domain.py", "builder.py", "frameworks.py") and any(k in f.read_text(encoding="utf-8") for k in sql)]
    assert bad == []


def test_resolver_sees_relative_imports():
    # guards the check itself: legacy/common.py imports the web layer relatively
    assert "zeka.core.web" in _imports(ZEKA / "legacy" / "common.py")


def test_no_module_imports_another_module_s_repo():
    """SPEC.md: modules call each other's service, never their repo (Checkpoint E, AR-E8)."""
    bad = {}
    for f in ZEKA.rglob("*.py"):
        rel = f.relative_to(ZEKA).parts
        own = rel[1] if rel[0] == "modules" else None
        for m in _imports(f):
            p = m.split(".")
            if len(p) >= 4 and p[:2] == ["zeka", "modules"] and p[3] == "repo" and p[2] != own:
                bad.setdefault(str(f.relative_to(ZEKA)), set()).add(m)
    assert not bad, bad


def test_the_syllabus_assistant_never_calls_an_external_ai():
    """The syllabus program (SA-17): the batch drafts run with no person's consent, so the assistant stays offline; an
    LLM added to it needs ``identity/privacy.allowed`` first and a job never has a consenting person."""
    path = ZEKA / "legacy" / "syllabus_gen.py"
    called = {n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
              for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(n, ast.Call)}
    assert "llm_chat" not in called and not [m for m in _imports(path) if m.endswith(".llm_chat")]


JOURNAL_TABLES = ("grades", "final_grades", "attendance", "attendance_opening", "grade_changes", "grade_events")
SEEDS = ("legacy/store.py", "legacy/radar_seed.py")      # the demo seed, written before the ledger's genesis


def test_only_the_journal_s_repo_writes_the_journal_s_tables():
    """Task 49 (I-02): every write of a score, a final grade, a mark or an opening balance goes through journal.service,
    which writes its ledger event in the same transaction; its SQL is in journal/repo.py and nowhere else."""
    import re
    write = re.compile(r'\b(?:INSERT(?:\s+OR\s+\w+)?\s+INTO|UPDATE|DELETE\s+FROM|REPLACE\s+INTO)\s+"?(' + "|".join(JOURNAL_TABLES) + r')\b')
    bad, seen = {}, set()
    for f in ZEKA.rglob("*.py"):
        rel = f.relative_to(ZEKA).as_posix()
        seen.add(rel)
        if rel == "modules/journal/repo.py" or rel in SEEDS:
            continue
        found = sorted(set(write.findall(f.read_text(encoding="utf-8"))))
        if found:
            bad[rel] = found
    assert not bad, bad
    # SA-37 (1): the classroom program's files are among those read (its scores go through journal.service only)
    assert {"modules/classwork/service.py", "modules/classwork/repo.py", "modules/classwork/routes.py"} <= seen


def test_the_generic_writers_never_reach_the_journal_s_tables():
    """The import's generic insert and update refuse them, every import link onto them has a writer of the journal's,
    and the erasure of a person (Task 40) never deletes their rows."""
    import pytest
    from zeka.modules.identity.repo import INVENTORY
    from zeka.modules.integration import importer, repo
    assert set(JOURNAL_TABLES) <= set(repo.JOURNAL_TABLES)
    assert {link for link, (table, _, _) in importer.TARGETS.items() if table in JOURNAL_TABLES} <= set(importer.WRITERS)
    for name in JOURNAL_TABLES:
        with pytest.raises(ValueError):
            repo.insert(None, name, {"x": 1})
        with pytest.raises(ValueError):
            repo.update(None, name, 1, {"x": 1})
    assert not [k for k, (_, action) in INVENTORY.items() if k[0] in JOURNAL_TABLES and action == "delete"]
def test_the_web_push_crypto_is_core_and_pure():
    """Task 50 (CW-01): core/webpush.py imports the standard library only: no I/O, no clock, no legacy or modules."""
    mods = _imports(ZEKA / "core" / "webpush.py")
    assert not [m for m in mods if m.split(".")[0] in ("os", "socket", "http", "urllib", "sqlite3", "time", "datetime", "random", "zeka")], mods


def test_a_domain_importing_core_web_is_still_caught():
    # guards the boundary rule above: the web layer itself, or a name from it, is refused in a domain file
    names = ["zeka.core.web", "zeka.core.web.HTTPError", "http.client", "urllib.parse"]
    assert all(any(m == x or m.startswith(x + ".") for x in FORBIDDEN_IN_DOMAIN) for m in names)
    assert not any("zeka.core.webpush" == x or "zeka.core.webpush".startswith(x + ".") for x in FORBIDDEN_IN_DOMAIN)



def test_the_classwork_file_checks_are_pure():
    """Task 50 (CW-09): filecheck reads only the open file it is given: no database, network, clock, OS or unpacking library."""
    mods = _imports(ZEKA / "modules" / "classwork" / "filecheck.py")
    assert not [m for m in mods if m.split(".")[0] in ("os", "socket", "http", "urllib", "sqlite3", "time", "datetime", "zipfile", "shutil")
                or (m.startswith("zeka.") and not m.startswith("zeka.core.i18n"))], mods


def test_classwork_sends_no_work_to_an_llm_or_the_search_index():
    """Task 50 (SA-18): a student's text and files stay with classwork: no LLM client, no tutor index, no engine; the file
    reader the similarity job runs in a child process imports nothing of the package."""
    for f in (ZEKA / "modules" / "classwork").glob("*.py"):
        src = f.read_text(encoding="utf-8")
        assert not any(x in src for x in ("llm_chat", "INDEX[", "log_index", "legacy.engine", "import engine")), f.name
    mods = _imports(ZEKA / "modules" / "classwork" / "textx.py")
    assert not [m for m in mods if m.startswith("zeka") or m.split(".")[0] in ("socket", "http", "urllib", "sqlite3", "subprocess")], mods


MESSAGING_TABLES = ("conversation_messages", "message_terms", "conversation_members", "conversation_targets", "channel_reads",
                    "message_files", "message_reports", "conversations")


def test_messages_never_reach_the_ai_its_index_or_an_outside_service():
    """Task 52 (MSA-32): messaging takes only the tokeniser and the stemmer of the engine; it calls no LLM, no tutor index,
    no webhook or export; its tables are read by its repo (and the privacy inventory) only, and the AI's modules, the
    integrations and the leadership's indicators never import it."""
    import re
    for f in (ZEKA / "modules" / "messaging").glob("*.py"):
        src = f.read_text(encoding="utf-8")
        assert not any(x in src for x in ("llm_chat", "INDEX[", "log_index", "webhooks", "integration")), f.name
        assert set(re.findall(r"\bengine\.(\w+)", src)) <= {"tokens", "stem"}, f.name
    sql = re.compile(r"\b(?:FROM|JOIN|INTO|UPDATE|TABLE)\s+(" + "|".join(MESSAGING_TABLES) + r")\b")
    bad = {}
    for f in ZEKA.rglob("*.py"):
        rel = f.relative_to(ZEKA).as_posix()
        if rel.startswith(("legacy/tutor", "legacy/engine", "modules/assistant", "modules/ai", "modules/integration", "modules/insight")):
            assert not [m for m in _imports(f) if m.startswith("zeka.modules.messaging")], rel
        if rel not in ("modules/messaging/repo.py", "modules/identity/repo.py"):
            found = sorted(set(sql.findall(f.read_text(encoding="utf-8"))))
            if found:
                bad[rel] = found
    assert not bad, bad


def test_the_planner_s_tables_are_its_own_and_it_reads_the_others_through_their_services():
    """Task 54 (STA-13 a, PL-02): only the planner's repo (and the privacy inventory) names a planner table, so no
    academic decision reads a planner row; the planner reads every other module through its service, never a repo, the
    tutor index or an LLM."""
    import re
    sql = re.compile(r"\b(?:FROM|JOIN|INTO|UPDATE|TABLE)\s+(planner_\w+)\b")
    bad = {}
    for f in ZEKA.rglob("*.py"):
        rel = f.relative_to(ZEKA).as_posix()
        if rel not in ("modules/planner/repo.py", "modules/identity/repo.py"):
            found = sorted(set(sql.findall(f.read_text(encoding="utf-8"))))
            if found:
                bad[rel] = found
    assert not bad, bad
    for f in (ZEKA / "modules" / "planner").glob("*.py"):
        mods = _imports(f)
        assert not [m for m in mods if m.endswith(".repo") and not m.startswith("zeka.modules.planner")], f.name
        src = f.read_text(encoding="utf-8")
        assert not any(x in src for x in ("llm_chat", "INDEX[", "log_index", "messaging")), f.name


def test_the_planner_reaches_a_model_only_through_the_ai_service():
    """Task 54 (A-04, STA-30, STA-32): the student assistant asks a model only through ``ai.service`` (its gate, its
    reservation, its masking sender), never the provider, the AI's rules, the engine's ``llm_chat`` or the tutor."""
    for f in (ZEKA / "modules" / "planner").glob("*.py"):
        mods = _imports(f)
        ai = sorted({m for m in mods if m.startswith("zeka.modules.ai.")})       # ``from ..ai import X`` names zeka.modules.ai.X
        assert ai in ([], ["zeka.modules.ai.service"]), (f.name, ai)
        assert not [m for m in mods if m in ("zeka.legacy.engine", "zeka.legacy.tutor") or m.endswith(".provider")], (f.name, mods)
        assert "provider.chat" not in f.read_text(encoding="utf-8"), f.name
    assert "zeka.modules.ai.service" in _imports(ZEKA / "modules" / "planner" / "chat.py")


def test_the_teaching_documents_reach_the_ai_only_through_its_service():
    """Task 53 (F3, C-12): the content module calls ``ai.service`` (gate, reserve, compose, the event) and never the AI's
    domain, provider or repo: the prompt, the masking, the counting and the output check are the AI module's."""
    bad = {str(f.relative_to(ZEKA)): m for f in (ZEKA / "modules" / "content").glob("*.py") for m in _imports(f)
           if m.startswith("zeka.modules.ai.") and not m.startswith("zeka.modules.ai.service")}
    assert not bad, bad
    assert any(m.startswith("zeka.modules.ai.service") for m in _imports(ZEKA / "modules" / "content" / "draft.py"))
