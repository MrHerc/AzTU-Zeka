"""The grade ledger's key and MAC (Task 49, I-01; SA-08, SA-34)."""
import os
import secrets

import pytest

from zeka.core import ledger
from zeka.legacy import store

KEY = "00112233445566778899aabbccddeeff102132435465768798a9bacbdcedfe0f"
FIELDS = {"seq": 1, "at": "2026-11-19T10:00:00", "kind": "draft", "actor_id": 3, "actor_role": "teacher", "session": "a1b2c3d4",
          "request_id": "0" * 32, "course_id": 2, "user_id": 7, "component": "Kollokvium", "lesson_id": None,
          "old": None, "new": '{"score":"16.70","status":"draft"}', "reason": None, "ref": None, "kid": "k1", "prev": "0" * 64}
# HMAC-SHA256 of the canonical text of FIELDS under KEY: the same on Python 3.10-3.13 and every platform
CANONICAL = ('{"actor_id":3,"actor_role":"teacher","at":"2026-11-19T10:00:00","component":"Kollokvium","course_id":2,"kid":"k1",'
             '"kind":"draft","lesson_id":null,"new":"{\\"score\\":\\"16.70\\",\\"status\\":\\"draft\\"}","old":null,'
             '"prev":"0000000000000000000000000000000000000000000000000000000000000000","reason":null,"ref":null,'
             '"request_id":"00000000000000000000000000000000","seq":1,"session":"a1b2c3d4","user_id":7}')
GOLDEN = "c5ac0b28943ebb078a56fce061640122437946273e65256b36b7a7447a653670"


@pytest.fixture
def key_file(tmp_path, monkeypatch):
    """A key of the test's own; the demo key is loaded back afterwards (later tests chain with it)."""
    path = tmp_path / "keys" / "integrity.key"
    path.parent.mkdir()
    path.write_text(f"# rotated 2026-11\nk0:{secrets.token_hex(32)}\nk1:{KEY}\n")
    path.chmod(0o600)
    monkeypatch.setenv(ledger.ENV, str(path))
    yield path
    monkeypatch.delenv(ledger.ENV)
    ledger.load(store.DATA, False)


def test_the_mac_of_the_same_fields_is_the_same_bytes_everywhere(key_file, tmp_path):
    ledger.load(tmp_path / "data", False)
    assert ledger.current() == "k1", "the last line signs"
    assert ledger.canonical(FIELDS) == CANONICAL
    assert ledger.mac("k1", FIELDS) == GOLDEN
    assert ledger.verify("k1", FIELDS, GOLDEN) and ledger.known("k0"), "an older key still verifies"
    assert not ledger.verify("k0", FIELDS, GOLDEN) and not ledger.verify("zz", FIELDS, GOLDEN), "an unknown key id is never valid"
    assert not ledger.verify("k1", {**FIELDS, "seq": 2}, GOLDEN), "every column is in the MAC, the sequence number too"


def test_a_score_is_canonical_text_never_a_float():
    assert ledger.num(16.7) == "16.70" and ledger.num(0) == "0.00" and ledger.num(None) is None
    with pytest.raises(TypeError):
        ledger.canonical({"score": 16.7})


@pytest.mark.parametrize("text, problem", [
    (f"k1:{secrets.token_hex(16)}", "at least 32"),
    ("k1:" + "61" * 32, "not random"),
    (f"k1:{KEY}\nk1:{secrets.token_hex(32)}", "repeated"),
    ("k1:xyz", "hexadecimal"),
    (f"k 1:{KEY}", "kid:hex"),
    ("# nothing", "no key"),
])
def test_a_weak_or_malformed_key_file_is_refused(text, problem):
    with pytest.raises(ledger.KeyProblem, match=problem):
        ledger.parse(text)


def test_a_demo_key_is_made_once_in_the_data_directory_and_prod_never_takes_it(tmp_path, monkeypatch):
    monkeypatch.delenv(ledger.ENV, raising=False)
    data = tmp_path / "data"
    try:
        ledger.load(data, False)
        made = (data / ledger.DEMO_NAME).read_text()
        assert made.startswith(ledger.DEMO_MARK) and ledger.parse(made)[1]
        if os.name == "posix":
            assert (data / ledger.DEMO_NAME).stat().st_mode & 0o777 == 0o600
        ledger.load(data, False)
        assert (data / ledger.DEMO_NAME).read_text() == made, "made once"
        with pytest.raises(ledger.KeyProblem, match="is not set"):
            ledger.load(data, True)
        outside = tmp_path / "copy.key"
        outside.write_text(made)
        outside.chmod(0o600)
        monkeypatch.setenv(ledger.ENV, str(outside))
        with pytest.raises(ledger.KeyProblem, match="demo key"):
            ledger.load(data, True)
    finally:
        monkeypatch.delenv(ledger.ENV, raising=False)
        ledger.load(store.DATA, False)


@pytest.mark.skipif(os.name != "posix", reason="file modes")
def test_prod_refuses_a_key_others_can_read_or_one_inside_the_data_directory(tmp_path):
    data = tmp_path / "data"
    (data / "sub").mkdir(parents=True)
    inside = data / "sub" / "k.key"
    inside.write_text(f"k1:{KEY}\n")
    inside.chmod(0o600)
    assert any("outside the data directory" in p for p in ledger.problems(inside, data))
    wide = tmp_path / "k.key"
    wide.write_text(f"k1:{KEY}\n")
    wide.chmod(0o644)
    assert any("chmod 400 or 600" in p for p in ledger.problems(wide, data))
    wide.chmod(0o400)
    assert ledger.problems(wide, data) == []
