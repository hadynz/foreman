"""Password setup runs separately from jobs and the ordinary key-only check."""

import asyncio
import base64
import os
import secrets
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from factory.modules.machines import connect, machines, runtime
from factory.procs import Result

HOST = "[workshop]:2200 ssh-ed25519 sample"
PRINT = "ED25519 SHA256:sample"
LINE = "restrict ssh-ed25519 example factory"


@pytest.fixture
def machine(desk, monkeypatch):
    made = desk.http.post("/api/machines", json=dict(name="box", os="linux", host="workshop", port=2200, user="build"))
    mid = made.json()["machine"]["id"]

    async def scan(machine):
        return [HOST]

    async def printed(argv, **kwargs):
        assert kwargs["stdin"] == (HOST + "\n").encode()
        return Result(0, "256 SHA256:sample workshop (ED25519)", "")

    async def public(engine):
        return {"authorized_keys_line": LINE}

    monkeypatch.setattr(machines, "scan", scan)
    monkeypatch.setattr(connect, "run", printed)
    monkeypatch.setattr(machines, "key_view", public)
    return f"https://testserver/api/machines/{mid}"


def confirm(desk, machine):
    view = desk.http.post(machine + "/fingerprint").json()
    assert view["fingerprint"] == PRINT
    assert (view["host"], view["port"], view["user"]) == ("workshop", 2200, "build")
    return desk.http.post(machine + "/confirm", json=view).json()["confirmation"]


def test_require_https_owner_and_explicit_confirmation(desk, machine, monkeypatch):
    async def never(*args, **kwargs):
        pytest.fail("SSH must not run")

    monkeypatch.setattr(connect, "stream", never)
    body = {"password": secrets.token_urlsafe(), "confirmation": "", "challenge": "", "fingerprint": PRINT}
    for action in ("/fingerprint", "/confirm", "/install-key"):
        url = machine.replace("https:", "http:") + action
        refused = desk.http.post(url, json=body, headers={"X-Forwarded-Proto": "https"})
        assert refused.status_code == 403 and refused.json()["error"]["code"] == "https_required"
    view = desk.http.post(machine + "/fingerprint").json()
    assert not desk.http.get("/api/machines").json()["machines"][0]["host_key_fingerprints"]
    assert desk.http.post(machine + "/confirm", json=view | {"fingerprint": "other"}).status_code == 409
    assert desk.http.post(machine + "/install-key", json=body | {"confirmation": view["challenge"]}).status_code == 409
    desk.http.cookies.clear()
    for action in ("/fingerprint", "/confirm", "/install-key"):
        assert desk.http.post(machine + action, json=body).status_code == 401


@pytest.mark.parametrize("edit", [{"user": "other"}, {"port": 2222}, {"host": "elsewhere"}, {"os": "windows"}])
def test_confirmation_does_not_follow_a_machine_edit(desk, machine, edit):
    proof = confirm(desk, machine)
    assert desk.http.post(machine + "/settings", json=edit).is_success
    response = desk.http.post(
        machine + "/install-key", json={"confirmation": proof, "password": secrets.token_urlsafe()}
    )
    assert response.status_code == 409 and response.json()["error"]["code"] == "verify_again"


def test_expired_confirmation_and_changed_pin_both_require_a_new_scan(desk, machine):
    pending = runtime(desk.engine).verifications
    proof = confirm(desk, machine)
    (key,) = pending
    pending[key] = replace(pending[key], expires=0)
    data = {"password": secrets.token_urlsafe(), "confirmation": proof}
    assert desk.http.post(machine + "/install-key", json=data).status_code == 409
    data["confirmation"] = confirm(desk, machine)
    with desk.store.write() as conn:
        conn.execute("UPDATE machines SET host_key = 'different'")
    assert desk.http.post(machine + "/install-key", json=data).status_code == 409


def test_changed_pin_and_unreachable_machine_never_offer_password_setup(desk, machine, monkeypatch):
    confirm(desk, machine)

    async def changed(machine):
        return [HOST + "other"]

    async def absent(machine):
        raise RuntimeError("no reply")

    for scan, code in [(changed, "host_changed"), (absent, "unreachable")]:
        monkeypatch.setattr(machines, "scan", scan)
        assert desk.http.post(machine + "/fingerprint").json()["error"]["code"] == code
        assert desk.http.get("/api/machines").json()["machines"][0]["host_key_fingerprints"] == [PRINT]


def test_password_only_reaches_askpass_once_and_retry_uses_a_new_password(desk, machine, monkeypatch, caplog):
    proof = confirm(desk, machine)
    attempts = []
    locations = []

    async def ssh(argv, out, *, env, merge_errors):
        assert not merge_errors
        assert "StrictHostKeyChecking=yes" in argv and "NumberOfPasswordPrompts=1" in argv
        assert "PreferredAuthentications=password" in argv and "IdentityAgent=none" in argv
        assert "PubkeyAuthentication=no" in argv and "KbdInteractiveAuthentication=no" in argv
        assert env["SSH_ASKPASS_REQUIRE"] == "force"
        assert password not in repr((argv, env)) and LINE in argv[-1]
        folder = Path(env["FACTORY_ASKPASS_SOCKET"]).parent
        locations.append(folder)
        assert folder.stat().st_mode & 0o777 == 0o700
        assert (folder / "known_hosts").read_text() == HOST + "\n"

        async def ask():
            helper = await asyncio.create_subprocess_exec(
                env["SSH_ASKPASS"], "build@workshop's password: ", env=env, stdout=asyncio.subprocess.PIPE
            )
            return (await helper.communicate())[0]

        assert await ask() == password.encode() + b"\n"
        assert await ask() == b""
        attempts.append(True)
        if len(attempts) == 1:
            return 255, f"{password} Permission denied (publickey,password)."
        out(b"factory-installed\n")
        return 0, ""

    monkeypatch.setattr(connect, "stream", ssh)
    for attempt in (1, 2):
        password = " " + secrets.token_urlsafe() + " $'! "
        data = {"confirmation": proof, "password": password}
        result = desk.http.post(machine + "/install-key", json=data)
        if attempt == 1:
            assert result.json()["error"]["code"] == "password_refused"
        else:
            assert result.json() == {"ok": True}
        assert password not in result.text + caplog.text + desk.http.get("/api/machines").text
        assert password.encode() not in desk.store.path.read_bytes()
        assert password not in repr(runtime(desk.engine).verifications)
        assert not locations[-1].exists()
    assert desk.http.post(machine + "/install-key", json=data).status_code == 409
    assert len(attempts) == 2


@pytest.mark.parametrize(
    ("error", "code"),
    [
        ("Permission denied (publickey).", "password_disabled"),
        ("Host key verification failed.", "host_changed"),
        ("Connection refused", "unreachable"),
    ],
)
def test_ssh_refusals_are_safe_and_allow_a_fresh_check(desk, machine, monkeypatch, error, code):
    proof = confirm(desk, machine)
    password = secrets.token_urlsafe()

    async def ssh(argv, out, **kwargs):
        out(password.encode())
        return 255, error + password

    monkeypatch.setattr(connect, "stream", ssh)
    result = desk.http.post(machine + "/install-key", json={"confirmation": proof, "password": password})
    assert result.json()["error"]["code"] == code and password not in result.text
    assert confirm(desk, machine) != proof


@pytest.mark.parametrize("system", ["linux", "macos"])
def test_shell_installs_once_and_preserves_a_file_with_no_last_newline(system, tmp_path):
    folder = tmp_path / ".ssh"
    folder.mkdir()
    keys = folder / "authorized_keys"
    other = "# keep this\nssh-ed25519 other"
    keys.write_text(other)
    for _ in range(2):
        subprocess.run(
            ["sh", "-c", connect.command(system, LINE)], env=os.environ | {"HOME": str(tmp_path)}, check=True
        )
    assert keys.read_text() == other + "\n" + LINE + "\n"
    assert folder.stat().st_mode & 0o777 == 0o700 and keys.stat().st_mode & 0o777 == 0o600


def test_windows_uses_the_signed_in_users_group_and_restricts_the_shared_file():
    command = connect.command("windows", LINE)
    assert command.startswith("powershell.exe ") and len(command) < 8191
    script = base64.b64decode(command.split()[-1]).decode("utf-16-le")
    assert "WindowsIdentity]::GetCurrent()" in script and "S-1-5-32-544" in script
    assert r"ssh\administrators_authorized_keys" in script and r".ssh\authorized_keys" in script
    assert "S-1-5-18" in script and "Set-Acl" in script and "SetAccessRuleProtection($true, $false)" in script
    assert "-cnotcontains $line" in script and "AppendAllText" in script and LINE in script
