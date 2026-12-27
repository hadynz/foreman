from fastapi.testclient import TestClient

from factory import __version__
from factory.api import COOKIE, REQUEST_HEADER, create_app

PASSWORD = "a long enough password"


def error(response) -> str:
    return response.json()["error"]["code"]


def test_health_needs_no_sign_in(client, store):
    r = client.get("/api/health")

    assert r.status_code == 200
    # `build` is the version that runs: a page that waits for an update reads it without a sign-in.
    assert r.json() == {"status": "ok", "version": __version__, "schema": store.schema_version(), "build": "dev"}


def test_setup_says_whether_the_install_is_claimed(client, code):
    assert client.get("/api/setup").json() == {"claimed": False}

    client.post("/api/setup/claim", json={"code": code, "name": "Sam", "password": PASSWORD})

    assert client.get("/api/setup").json() == {"claimed": True}


def test_claiming_signs_the_owner_in(client, code):
    r = client.post("/api/setup/claim", json={"code": code, "name": "Sam", "password": PASSWORD})

    assert r.status_code == 200 and r.json() == {"owner": {"name": "Sam"}}
    assert client.get("/api/me").json() == {"owner": {"name": "Sam"}}


def test_the_sign_in_cookie_is_hidden_from_page_scripts(client, code):
    r = client.post("/api/setup/claim", json={"code": code, "name": "Sam", "password": PASSWORD})

    cookie = r.headers["set-cookie"].lower()
    assert cookie.startswith(f"{COOKIE}=") and "httponly" in cookie and "samesite=lax" in cookie
    assert "secure" not in cookie  # plain http here; set on https


def test_the_cookie_is_marked_secure_over_https(store, code):
    https = TestClient(create_app(store), base_url="https://factory.test", headers={REQUEST_HEADER: "1"})

    r = https.post("/api/setup/claim", json={"code": code, "name": "Sam", "password": PASSWORD})

    assert "secure" in r.headers["set-cookie"].lower()


def test_a_wrong_code_is_refused(client, code):
    r = client.post("/api/setup/claim", json={"code": "AAAA-AAAA-AAAA", "name": "Sam", "password": PASSWORD})

    assert r.status_code == 403 and error(r) == "wrong_setup_code"
    assert client.get("/api/me").status_code == 401


def test_the_fifth_wrong_code_prints_a_new_one(client, code, announced):
    for _ in range(5):
        client.post("/api/setup/claim", json={"code": "AAAA-AAAA-AAAA", "name": "Sam", "password": PASSWORD})

    assert len(announced) == 1 and announced[0] != code
    r = client.post("/api/setup/claim", json={"code": announced[0], "name": "Sam", "password": PASSWORD})
    assert r.status_code == 200


def test_a_request_with_a_missing_field_says_which(client, code):
    r = client.post("/api/setup/claim", json={"code": code})

    assert r.status_code == 400 and error(r) == "bad_request"
    assert "name" in r.json()["error"]["message"] and "password" in r.json()["error"]["message"]


def test_routes_need_a_signed_in_owner(client):
    for path in ("/api/me", "/api/readiness"):
        r = client.get(path)
        assert r.status_code == 401 and error(r) == "not_signed_in", path


def test_a_changing_request_without_the_console_header_is_refused(store, code):
    other_page = TestClient(create_app(store))  # sends no X-Factory-Request

    r = other_page.post("/api/setup/claim", json={"code": code, "name": "Sam", "password": PASSWORD})

    assert r.status_code == 403 and error(r) == "not_from_console"
    # Reading still works, and nothing was changed.
    assert other_page.get("/api/setup").json() == {"claimed": False}


def test_a_changing_request_from_another_web_page_is_refused(owner_client):
    r = owner_client.post("/api/sign-out", headers={"Origin": "https://elsewhere.example"})

    assert r.status_code == 403 and error(r) == "not_from_console"
    assert owner_client.get("/api/me").status_code == 200  # still signed in


def test_a_changing_request_from_the_console_itself_passes(owner_client):
    r = owner_client.post("/api/sign-out", headers={"Origin": "http://testserver"})

    assert r.status_code == 200


def test_sign_out_then_sign_in(owner_client):
    assert owner_client.post("/api/sign-out").status_code == 200
    assert owner_client.get("/api/me").status_code == 401

    wrong = owner_client.post("/api/sign-in", json={"name": "Sam", "password": "not the password"})
    assert wrong.status_code == 401 and error(wrong) == "wrong_sign_in"

    right = owner_client.post("/api/sign-in", json={"name": "Sam", "password": PASSWORD})
    assert right.status_code == 200
    assert owner_client.get("/api/me").json() == {"owner": {"name": "Sam"}}


def test_readiness_of_a_claimed_install(owner_client):
    body = owner_client.get("/api/readiness").json()

    assert body["ready"] is False
    assert {item["key"]: item["ok"] for item in body["items"]} == {
        "owner": True,
        "agent_account": False,
        "project": False,
        "ticket_source": False,
        "reachable": False,
    }
    assert all(set(item) == {"key", "title", "ok", "blocks", "fix"} for item in body["items"])


def test_an_unknown_api_route_answers_in_json(client):
    r = client.get("/api/no-such-thing")

    assert r.status_code == 404 and error(r) == "not_found"


def test_the_built_console_is_served_with_a_fallback_to_its_index(store, tmp_path):
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<html>console</html>")
    (static / "assets" / "main.js").write_text("console.log('main')")
    (tmp_path / "outside.txt").write_text("not for serving")
    browser = TestClient(create_app(store, static))

    assert "console" in browser.get("/").text
    assert "console" in browser.get("/tickets/12").text  # a page the Console's own router handles
    assert "main" in browser.get("/assets/main.js").text
    assert "not for serving" not in browser.get("/../outside.txt").text
    assert browser.get("/assets/missing.js").status_code == 404  # a missing file is not a page
    assert browser.get("/favicon.ico").status_code == 404
    assert browser.get("/api/nope").status_code == 404  # never the index for an API path
