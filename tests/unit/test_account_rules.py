"""Rules of the two-administrator requests, the password links and the staff session's signal (Task 49, batch B3)."""
from datetime import datetime, timedelta

from zeka.modules.identity import domain


def test_a_network_is_an_ipv4_slash_24_or_an_ipv6_slash_48():
    assert domain.network("10.1.1.5") == domain.network("10.1.1.250") == "10.1.1.0/24"
    assert domain.network("10.1.2.5") != domain.network("10.1.1.5")
    assert domain.network("2001:db8:aa:1::5") == domain.network("2001:db8:aa:ffff::9") == "2001:db8:aa::/48"
    assert domain.network("::ffff:10.1.1.5") == "10.1.1.0/24", "a mapped address is the IPv4 one"
    assert domain.network("not an address") == "not an address" and domain.network(None) == ""


def test_a_browser_family_ignores_its_version_and_the_platform():
    chrome = "Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    assert domain.browser_family(chrome) == domain.browser_family(chrome.replace("131.0", "132.0")) == "Chrome"
    assert domain.browser_family(chrome + " Edg/131.0") == "Edge" and domain.browser_family("Firefox/133.0") == "Firefox"
    assert domain.browser_family("Version/17.1 Safari/605.1.15") == "Safari" and domain.browser_family(None) == "other"


def test_an_anomaly_is_another_network_or_another_browser_family():
    ff = "Mozilla/5.0 Gecko/20100101 Firefox/133.0"
    assert not domain.anomaly("10.1.1.5", "10.1.1.9", ff, ff.replace("133", "134"))
    assert domain.anomaly("10.1.1.5", "10.1.2.5", ff, ff)
    assert domain.anomaly("10.1.1.5", "10.1.1.5", ff, "Chrome/131.0")


def test_a_step_up_older_than_the_last_change_no_longer_holds():
    t = datetime(2026, 11, 19, 10, 0, 0)
    assert domain.stepup_state(True, t, None, t + timedelta(seconds=60)) == "ok"
    assert domain.stepup_state(True, t, t + timedelta(microseconds=1), t + timedelta(seconds=60)) == "required"
    assert domain.stepup_state(True, t + timedelta(microseconds=1), t, t + timedelta(seconds=60)) == "ok", "confirmed after the change"


def test_a_link_goes_only_to_an_address_that_has_settled():
    t = datetime(2026, 11, 19, 10, 0, 0)
    assert domain.settled(None, t, domain.EMAIL_SETTLE), "never changed since the account was made"
    assert not domain.settled(t - timedelta(days=6), t, domain.EMAIL_SETTLE)
    assert domain.settled(t - timedelta(days=7), t, domain.EMAIL_SETTLE)
    assert not domain.settled(t - timedelta(hours=23), t, domain.FORGOT_SETTLE)


def test_a_request_says_why_and_freezes_the_account_s_state():
    assert domain.request_reason_problem("xxx") and domain.request_reason_problem("aaaaaaaaaaaaaaa")
    assert domain.request_reason_problem("Telefonunu itirib, ərizə verdi") is None
    u = {"role": "teacher", "email": "a@b.az", "status": "active", "department_id": 3}
    g = [{"role": "office", "scope_type": "faculty", "scope_id": 1}]
    assert domain.frozen(u, g) == {"role": "teacher", "email": "a@b.az", "status": "active", "department_id": 3, "grants": ["office:faculty:1"]}
    assert domain.frozen(u, g) != domain.frozen({**u, "email": "c@d.az"}, g)


def test_a_link_s_token_is_256_bits_and_only_its_hash_is_kept():
    token = domain.reset_token()
    assert len(token) == 43 and domain.token_hash(token) != token and len(domain.token_hash(token)) == 64
    assert set(domain.REQUEST_KINDS) == {"temp_password", "mfa_reset", "sso_link", "sso_settings", "role_change", "email_change",
                                         "dept_change", "reactivate", "role_grant"}
