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
    bad = {str(f.relative_to(ZEKA)): m for f in [*ZEKA.glob("modules/*/domain.py"), solver] for m in _imports(f)
           if m == "sqlite3" or m.startswith(FORBIDDEN_IN_DOMAIN)}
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
    bad = {}
    for f in ZEKA.rglob("*.py"):
        rel = f.relative_to(ZEKA).as_posix()
        if rel == "modules/journal/repo.py" or rel in SEEDS:
            continue
        found = sorted(set(write.findall(f.read_text(encoding="utf-8"))))
        if found:
            bad[rel] = found
    assert not bad, bad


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
