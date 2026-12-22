"""tools/loadtest.py --fail-on-errors (handover 2026-12-21): any error of the run is an exit 1."""
from types import SimpleNamespace

import loadtest


def rep(**kw):
    return {"5xx": 0, "4xx": 0, "conn_errors": 0, **kw}


def test_read_counts_every_non_2xx_answer():
    assert loadtest.errors(rep(), {"errors_by_route": {}}, "read") == 0
    extra = {"errors_by_route": {"GET /api/courses": {"503": 2}, "GET /api/student/home": {"503": 1, "0": 1}}}
    assert loadtest.errors(rep(**{"5xx": 3, "conn_errors": 1}), extra, "read") == 4


def test_exam_expects_4xx_but_not_a_failed_board_poll_or_a_lost_answer():
    assert loadtest.errors(rep(**{"4xx": 5}), {"lost": 0, "board_errors": 0, "exam_verify": 0}, "exam") == 0
    assert loadtest.errors(rep(), {"lost": 0, "board_errors": 1, "exam_verify": 0}, "exam") == 1
    assert loadtest.errors(rep(**{"5xx": 2}), {"lost": -1, "board_errors": 0, "exam_verify": 1}, "exam") == 4


def test_chat_counts_a_lost_or_doubled_message_and_a_delivery_gap():
    assert loadtest.errors(rep(), {"errors_by_route": {}, "lost": 0, "duplicates": 0, "delivery_gaps": 0}, "chat") == 0
    assert loadtest.errors(rep(), {"errors_by_route": {}, "lost": 1, "duplicates": 1, "delivery_gaps": 1}, "chat") == 3


def test_main_exits_1_on_a_503(monkeypatch):
    """main's own decision, with the dataset, the server and the clients replaced: one 503 among the answers."""
    class Pool:
        def __init__(self, *a):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def map(self, fn, jobs):
            return [[(0.01, 200, "GET /api/courses", False), (0.02, 503, "GET /api/courses", False)]]

    builder = SimpleNamespace(start=lambda: None, join=lambda: None, exitcode=0)
    ctx = SimpleNamespace(Process=lambda **kw: builder, Pool=Pool)
    monkeypatch.setattr(loadtest.multiprocessing, "get_context", lambda _: ctx)
    monkeypatch.setattr(loadtest, "start_server", lambda *a: SimpleNamespace(terminate=lambda: None, communicate=lambda timeout=None: (b"", b"")))
    monkeypatch.setattr(loadtest, "sessions", lambda *a: ([], []))
    monkeypatch.setattr(loadtest, "cw_sessions", lambda *a: {})
    argv = ["--scenario", "read", "--users", "1", "--seconds", "1", "--clients", "1"]
    assert loadtest.main(argv) == 0, "without the flag a run reports and exits 0"
    assert loadtest.main(argv + ["--fail-on-errors"]) == 1
