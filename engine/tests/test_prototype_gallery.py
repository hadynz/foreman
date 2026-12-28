"""The Console can browse old and new revisions. Sharing is always an owner action."""

import base64
import hashlib

import pytest

from factory.modules.ideas import runtime
from factory.store import now


@pytest.fixture
def published(desk):
    ticket = desk.ticket(desk.project("Books")["id"], title="Quick Find", start=False)
    with desk.store.write() as conn:
        for n in (1, 2):
            folder = f"T-7/r{n}"
            root = runtime(desk.engine).prototypes_dir / folder
            root.mkdir(parents=True)
            (root / "index.html").write_text(f"Option {n}")
            conn.execute(
                "INSERT INTO previews(id,ticket_id,rev,title,path,folder,created_at) VALUES (?,?,?,?,?,?,?)",
                (n, ticket["id"], n, "Search", f"internal-{n}", folder, now()),
            )
    return ticket["id"]


def test_browse_choose_and_clear(desk, published):
    http = desk.http
    listing = http.get("/api/prototypes")
    assert listing.status_code == 200
    assert "internal-" not in listing.text
    assert [r["rev"] for r in listing.json()["items"]] == [2, 1]
    item = listing.json()["items"][0]
    assert item["project"] == "Books" and item["ticket_title"] == "Quick Find"
    assert item["ticket_id"] == published and not item["selected"]
    from factory import work

    with desk.store.write() as conn:
        work.comment(conn, published, "owner", "Sam", "Prefer the row.", preview_id=1)
        work.comment(conn, published, "owner", "Sam", "Keep the count.", preview_id=1)
        work.comment(conn, published, "owner", "Sam", "Separate note.")
    second, first = http.get("/api/prototypes").json()["items"]
    assert first["feedback"] == "Keep the count." and first["feedback_author"] == "Sam"
    assert second["feedback"] is None
    for preview in (1, 2):
        assert http.post(f"/api/prototypes/{preview}/selection").is_success
        assert [i["id"] for i in http.get("/api/prototypes").json()["items"] if i["selected"]] == [preview]
    assert http.delete("/api/prototypes/2/selection").is_success
    assert not any(i["selected"] for i in http.get("/api/prototypes").json()["items"])
    assert http.post("/api/prototypes/99/selection").status_code == 404


def test_private_links_are_configured_by_owner(desk, published):
    from factory.modules.ideas.sharing import private_link

    http = desk.http
    with desk.store.read() as conn:
        assert private_link(conn, 1) is None
    for unsafe in ("javascript:alert(1)", "https://a:b@host", "http://x/?secret", "https://x/a", "https://x)bad"):
        assert http.post("/api/prototypes/address", json={"address": unsafe}).status_code == 400
    base = "https://factory.internal:8080"
    assert http.post("/api/prototypes/address", json={"address": base + "/"}).is_success
    with desk.store.read() as conn:
        assert private_link(conn, 1) == f"{base}/tickets/{published}?prototype=1"
    assert http.post("/api/prototypes/address", json={"address": ""}).is_success
    with desk.store.read() as conn:
        assert private_link(conn, 1) is None


def test_share_is_an_independent_revocable_capability(desk, published):
    http = desk.http
    route = "/api/prototypes/1/share"
    first = http.post(route).json()["path"]
    assert "internal-" not in first
    assert http.get(first).text == "Option 1"
    new = http.post(route).json()["path"]
    assert http.get(first).status_code == 404
    assert http.get(new).headers["content-security-policy"].startswith("sandbox")
    with desk.store.read() as conn:
        assert (
            conn.execute("SELECT share_hash FROM previews WHERE id=1").fetchone()[0]
            == hashlib.sha256(new.split("/")[-2].encode()).hexdigest()
        )
    assert http.delete(route).is_success
    assert http.get(new).status_code == 404
    assert http.get("/previews/internal-1/").text == "Option 1"
    assert http.post("/api/prototypes/1/snapshot").status_code == 409
    again = http.post(route).json()["path"]
    http.cookies.clear()
    assert http.get(again).text == "Option 1"
    assert http.get("/api/prototypes").status_code == 401
    assert http.post(route).status_code == 401
    assert http.delete(route).status_code == 401
    with desk.store.write() as conn:
        conn.execute("INSERT OR REPLACE INTO module_switches VALUES ('ideas',0)")
    assert http.get(again).status_code == 404


def test_snapshot_uses_the_issue_repository_only_after_explicit_request(desk, published, monkeypatch):
    from types import SimpleNamespace

    from factory import providers

    uploads = []
    assigned = False

    async def issue(number):
        assert number == 94
        return SimpleNamespace(assigned_to=lambda worker: assigned and worker == "sam")

    monkeypatch.setitem(providers.TICKET_SOURCES, "github", lambda *_: SimpleNamespace(worker="sam", issue=issue))

    async def send(name, media, path):
        uploads.append((name, media, path.read_bytes()))
        return "https://files.example/first.png"

    batch = SimpleNamespace(accepts=lambda media, size: True, send=send)
    host = SimpleNamespace(uploads=lambda engine, connection, repo: batch)
    monkeypatch.setattr(desk.engine, "repo_and_host", lambda repo: (repo, host))
    root = runtime(desk.engine).prototypes_dir / "T-7/r1"
    image = root / "thumbnail.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n")
    with desk.store.write() as conn:
        conn.execute("UPDATE previews SET has_thumbnail=1 WHERE id=1")
        conn.execute("UPDATE tickets SET issue=94 WHERE id=?", (published,))
        conn.execute("UPDATE repos SET issues=1 WHERE id=(SELECT repo_id FROM tickets WHERE id=?)", (published,))
        conn.execute(
            """UPDATE connections SET kind='github', settings='{"account":"sam", "installation_id":42}'
            WHERE id=(SELECT connection_id FROM repos WHERE id=(SELECT repo_id FROM tickets WHERE id=?))""",
            (published,),
        )
    assert desk.http.get("/api/prototypes/1/thumbnail").status_code == 404
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    image.write_bytes(png + b"unreviewed trailing bytes")
    assert desk.http.get("/api/prototypes/1/thumbnail").content == png
    route = "/api/prototypes/1/snapshot"
    assert desk.http.post(route).status_code == 409
    assert not uploads
    with desk.store.write() as conn:
        conn.execute("""UPDATE tickets SET issue_seen='{"assignees":["sam"]}' WHERE id=?""", (published,))
    # A stale assignment in the cache must not be enough to upload a file.
    assert desk.http.post(route).status_code == 409
    assert not uploads
    assigned = True
    assert desk.http.post(route).is_success
    assert desk.http.post(route).status_code == 409
    assert uploads == [("prototype-1.png", "image/png", png)]
    with desk.store.read() as conn:
        [comment] = conn.execute("SELECT * FROM ticket_comments WHERE preview_id=1")
        assert comment["body"] == "![Prototype revision 1](https://files.example/first.png)"
        assert comment["source_ref"] is None
