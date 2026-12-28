import re

import pytest

from factory import auth
from factory.auth import Refused

PASSWORD = "a long enough password"


def wrong(code: str) -> str:
    """A code of the right shape that is not `code`."""
    other = "AAAA-AAAA-AAAA"
    return other if other != code else "BBBB-BBBB-BBBB"


def test_a_setup_code_is_easy_to_read_and_type(code):
    assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}", code)
    assert not set(code) & set("0O1IL")


def test_the_store_keeps_only_the_codes_hash(store, code):
    with store.read() as conn:
        row = conn.execute("SELECT code_hash FROM setup_code").fetchone()
    assert code not in row["code_hash"] and len(row["code_hash"]) == 64


def test_the_code_claims_the_install_once(store, code):
    owner, token, _ = auth.claim(store, code, "Sam", PASSWORD)

    assert owner.name == "Sam"
    assert auth.owner_for(store, token) == owner
    with pytest.raises(Refused) as again:
        auth.claim(store, code, "Alex", PASSWORD)
    assert again.value.code == "already_claimed"


def test_the_code_is_accepted_however_it_is_typed(store, code):
    typed = " " + code.lower().replace("-", " ") + " "

    owner, _, _ = auth.claim(store, typed, "Sam", PASSWORD)

    assert owner.name == "Sam"


def test_a_wrong_code_is_refused_and_says_what_is_left(store, code):
    with pytest.raises(Refused) as refused:
        auth.claim(store, wrong(code), "Sam", PASSWORD)

    assert refused.value.code == "wrong_setup_code" and refused.value.status == 403
    assert "4 tries left" in refused.value.message
    assert auth.claim(store, code, "Sam", PASSWORD)[0].name == "Sam"  # the right code still works


def test_five_wrong_codes_make_a_new_one(store, code):
    for _ in range(auth.MAX_WRONG_CODES - 1):
        with pytest.raises(Refused):
            auth.claim(store, wrong(code), "Sam", PASSWORD)
    with pytest.raises(Refused) as fifth:
        auth.claim(store, wrong(code), "Sam", PASSWORD)

    new_code = fifth.value.new_code
    assert new_code and new_code != code
    with pytest.raises(Refused):
        auth.claim(store, code, "Sam", PASSWORD)  # the old code is dead
    assert auth.claim(store, new_code, "Sam", PASSWORD)[0].name == "Sam"


def test_a_restart_before_the_claim_makes_a_new_code(store, code):
    second = auth.issue_setup_code(store)

    assert second and second != code
    with pytest.raises(Refused):
        auth.claim(store, code, "Sam", PASSWORD)
    assert auth.claim(store, second, "Sam", PASSWORD)[0].name == "Sam"


def test_no_code_is_made_once_the_install_is_claimed(store, code):
    auth.claim(store, code, "Sam", PASSWORD)

    assert auth.issue_setup_code(store) is None


@pytest.mark.parametrize(
    ("name", "password", "refusal"),
    [
        ("", PASSWORD, "bad_name"),
        ("   ", PASSWORD, "bad_name"),
        ("x" * 61, PASSWORD, "bad_name"),
        ("Sam", "short", "weak_password"),
    ],
)
def test_a_bad_name_or_password_is_refused_without_using_a_try(store, code, name, password, refusal):
    with pytest.raises(Refused) as refused:
        auth.claim(store, code, name, password)

    assert refused.value.code == refusal
    with store.read() as conn:
        assert conn.execute("SELECT failed_tries FROM setup_code").fetchone()[0] == 0


def test_a_password_is_stored_as_a_hash_and_checks(store, code):
    auth.claim(store, code, "Sam", PASSWORD)
    with store.read() as conn:
        stored = conn.execute("SELECT password_hash FROM owners").fetchone()[0]

    assert PASSWORD not in stored and stored.startswith("scrypt$")
    assert auth.verify_password(PASSWORD, stored)
    assert not auth.verify_password(PASSWORD + "x", stored)
    assert not auth.verify_password(PASSWORD, "not a hash")


def test_sign_in_and_out(store, code):
    owner, _, _ = auth.claim(store, code, "Sam", PASSWORD)
    attempts = auth.Attempts()

    same, token = auth.sign_in(store, attempts, "sam", PASSWORD)  # names ignore case

    assert same == owner and auth.owner_for(store, token) == owner
    auth.sign_out(store, token)
    assert auth.owner_for(store, token) is None


def test_a_wrong_password_and_an_unknown_name_are_refused_alike(store, code):
    auth.claim(store, code, "Sam", PASSWORD)
    attempts = auth.Attempts()

    with pytest.raises(Refused) as wrong_password:
        auth.sign_in(store, attempts, "Sam", "not the password")
    with pytest.raises(Refused) as unknown:
        auth.sign_in(store, attempts, "Nobody", PASSWORD)

    assert wrong_password.value.code == unknown.value.code == "wrong_sign_in"
    assert wrong_password.value.message == unknown.value.message


def test_too_many_wrong_passwords_make_that_name_wait(store, code):
    auth.claim(store, code, "Sam", PASSWORD)
    clock = [1000.0]
    attempts = auth.Attempts(clock=lambda: clock[0])
    for _ in range(auth.Attempts.MAX):
        with pytest.raises(Refused):
            auth.sign_in(store, attempts, "Sam", "not the password")

    with pytest.raises(Refused) as locked:
        auth.sign_in(store, attempts, "Sam", PASSWORD)
    assert locked.value.code == "too_many_tries" and locked.value.status == 429

    clock[0] += auth.Attempts.LOCK + 1
    assert auth.sign_in(store, attempts, "Sam", PASSWORD)[0].name == "Sam"


def test_a_sign_in_that_has_ended_no_longer_works(store, code):
    _, token, _ = auth.claim(store, code, "Sam", PASSWORD)
    with store.write() as conn:
        conn.execute("UPDATE sign_ins SET expires_at = '2000-01-01T00:00:00Z'")

    assert auth.owner_for(store, token) is None
    assert auth.owner_for(store, None) is None and auth.owner_for(store, "made up") is None


def test_claiming_and_signing_in_are_logged(store, code):
    auth.claim(store, code, "Sam", PASSWORD)
    auth.sign_in(store, auth.Attempts(), "Sam", PASSWORD)

    with store.read() as conn:
        kinds = [r["kind"] for r in conn.execute("SELECT kind FROM events ORDER BY id")]
    assert kinds == ["owner_claimed", "signed_in"]
