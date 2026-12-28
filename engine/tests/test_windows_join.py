"""The PC calls only the two code-protected routes. SSH and Windows are stand-ins."""

import base64
import re
import secrets

import pytest
from fastapi.testclient import TestClient

from factory.modules.machines import join, machines, reach, runtime

ORIGIN = "http://factory.example:8123"
START = "/api/machines/join"


def issue(desk, origin=ORIGIN, project=None):
    response = desk.http.post(START, json={"origin": origin, "project_id": project})
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["command"].startswith(f"irm {origin}/join -Method Post -Body '")
    return START + "/" + data["id"], data["command"].split("'")[1]


def download(pc, code):
    response = pc.post("/join", content=code)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert response.headers["content-type"].startswith("text/plain")
    return re.search(r"token = '([^']+)'", response.text)[1], response.text


def report(token):
    raw = b"\0\0\0\x0bssh-ed25519\0\0\0\x20" + secrets.token_bytes(32)
    return dict(
        token=token,
        name="STUDIO",
        user="builder",
        addresses=["192.168.20.8"],
        host_key="ssh-ed25519 " + base64.b64encode(raw).decode(),
    )


@pytest.fixture
def pc(desk):
    return TestClient(desk.http.app)


def test_owner_only_one_use_and_windows_script(desk, pc):
    assert pc.post(START, headers={"X-Factory-Request": "1"}, json={"origin": ORIGIN}).status_code == 401
    path, code = issue(desk, "https://console.example:8443")
    assert pc.get(path).status_code == 401
    assert desk.http.get(path).json()["stage"] == "waiting"
    token, script = download(pc, code.lower())
    assert code not in script and token not in desk.http.get(path).text
    assert "https://console.example:8443/join/report" in script
    assert script.index("$user = $env:USERNAME") < script.index("-Verb RunAs")
    assert "Add-WindowsCapability" in script and "Start-Service sshd" in script
    assert "Enable-NetFirewallRule" in script and "New-NetFirewallRule" in script
    assert "administrators_authorized_keys" in script and ".ssh\\authorized_keys" in script
    assert "Select-String -LiteralPath" in script and "ssh_host_ed25519_key.pub" in script
    assert desk.http.get("/api/machines/key").json()["authorized_keys_line"] in script
    assert "PRIVATE KEY" not in script
    assert desk.http.get(path).json()["stage"] == "installing"
    assert pc.post("/join", content=code).status_code == 410
    assert pc.post("/join/report", json={"token": code}).status_code == 410
    assert pc.post("/join/report", json={"token": token, "error": "install"}).status_code == 204
    assert "offline" in desk.http.get(path).json()["message"]
    assert pc.post("/join/report", json=report(token)).status_code == 410
    assert desk.http.get("/api/machines").json()["machines"] == []


def test_expired_replaced_and_disabled_commands(desk, pc, monkeypatch):
    path, first = issue(desk)
    _, code = issue(desk)
    assert pc.post("/join", content=first).status_code == 410
    assert desk.http.get(path).json()["stage"] == "failed"
    token, _ = download(pc, code)
    (pending,) = runtime(desk.engine).joins.values()
    pending.expires = 0
    assert pc.post("/join/report", json=report(token)).status_code == 410
    monkeypatch.setattr(join, "LIFETIME", 0)
    expired, code = issue(desk)
    assert pc.post("/join", content=code).status_code == 410
    assert "expired" in desk.http.get(expired).json()["message"]
    desk.http.post("/api/modules/machines", json={"enabled": False})
    assert pc.post("/join", content=code).status_code == 404
    assert pc.post("/join/report", json=report(token)).status_code == 404
    assert not runtime(desk.engine).joins


def test_rate_limit_and_origin_validation(desk, pc):
    for origin in ("file:///tmp", "http://host/evil", "http://host';iex foo", "https://user@host", "http://a:90000"):
        assert desk.http.post(START, json={"origin": origin}).status_code == 400
    _, code = issue(desk)
    for _ in range(5):
        assert pc.post("/join", content="wrong").status_code == 410
    assert pc.post("/join", content=code).status_code == 429


def test_address_selection_pin_check_project_scope_and_repeat(desk, pc, monkeypatch):
    project = desk.project()
    other = desk.project("Other")
    calls = []

    async def ask(self, command):
        assert command == reach.CHECK and self.port == 22
        calls.append((self.host, self.known_hosts.read_text()))
        return (0, "factory-ok") if self.host == "192.168.20.8" else (255, "Host key verification failed")

    async def tools(there):
        return 0, "factory-ok PowerShell 5.1"

    async def locked(there):
        return "locked", "Desktop locked"

    monkeypatch.setattr(reach.Reach, "ask", ask)
    monkeypatch.setattr(reach, "tools", tools)
    monkeypatch.setattr(machines.desktop, "signed_in", locked)
    path, code = issue(desk)
    token, _ = download(pc, code)
    body = report(token)
    body["addresses"] = ["127.0.0.1", "::1", "fe80::1", "localhost", "10.0.0.5", "10.0.0.5", "192.168.20.8"]
    assert pc.post("/join/report", json=body | {"projects": [other["id"]]}).status_code == 400
    assert pc.post("/join/report", json=body).status_code == 204
    assert pc.post("/join/report", json=body).status_code == 410
    status = desk.http.get(path).json()
    assert status["stage"] == "done"
    machine = status["machine"]
    assert machine["ok"] and machine["projects"] == [] and machine["user"] == "builder"
    assert [line["ok"] for line in machine["checks"]] == [True, True, False, None, None]
    assert machine["host_key_fingerprints"][0].startswith("ED25519 SHA256:")
    assert [host for host, pin in calls] == ["10.0.0.5", "192.168.20.8", "192.168.20.8"]
    assert all(pin == f"{host} {body['host_key']}\n" for host, pin in calls)
    mid = machine["id"]
    desk.http.post(f"/api/machines/{mid}/settings", json={"notes": "Keep", "projects": [other["id"]]})
    path, code = issue(desk, project=project["id"])
    token, _ = download(pc, code)
    assert pc.post("/join/report", json=body | {"token": token}).status_code == 204
    (saved,) = desk.http.get("/api/machines").json()["machines"]
    assert saved["id"] == mid and saved["notes"] == "Keep" and saved["projects"] == [project["id"], other["id"]]
    path, code = issue(desk)
    token, _ = download(pc, code)
    assert pc.post("/join/report", json=report(token)).status_code == 204
    assert "unchanged" in desk.http.get(path).json()["message"]
    assert desk.http.get("/api/machines").json()["machines"] == [saved]


def test_unmatched_or_malformed_host_never_registered(desk, pc, monkeypatch):
    async def refused(*args):
        return False

    monkeypatch.setattr(join, "answers", refused)
    for changes, reason in [({}, "manual setup"), ({"host_key": "ssh-ed25519 bad\n* fake"}, "valid SSH host key")]:
        path, code = issue(desk)
        token, _ = download(pc, code)
        assert pc.post("/join/report", json=report(token) | changes).status_code == 204
        assert reason in desk.http.get(path).json()["message"]
        assert desk.http.get("/api/machines").json()["machines"] == []


def test_manual_setup_cancels_a_pending_report(desk, pc):
    path, code = issue(desk)
    token, _ = download(pc, code)
    assert desk.http.delete(path).status_code == 200
    assert pc.post("/join/report", json=report(token)).status_code == 410
    assert desk.http.get("/api/machines").json()["machines"] == []
