"""Pictures the owner pastes into a text box: kept by the Engine, tied to the text they were sent with,
shown to the owner, and readable by the agent."""

import struct
import zlib

import pytest

from factory import sessions
from factory.auth import Refused


def png(width: int = 2, height: int = 2) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = (b"\x00" + b"\x10\x80\xf0" * width) * height
    head = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def paste(desk, name: str = "Screenshot 1.png", data: bytes | None = None):
    return desk.http.post("/api/pictures", params={"name": name}, content=png() if data is None else data)


def test_a_pasted_picture_is_kept_and_can_be_shown_back(desk):
    made = paste(desk)
    assert made.status_code == 200, made.text
    picture = made.json()["picture"]
    assert picture["media_type"] == "image/png" and picture["name"] == "Screenshot 1.png"
    shown = desk.http.get(picture["url"])
    assert shown.status_code == 200 and shown.headers["content-type"] == "image/png" and shown.content == png()
    assert shown.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize(
    "data, said",
    [
        (b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "PNG, JPEG, GIF or WebP"),
        (b"not a picture at all", "PNG, JPEG, GIF or WebP"),
        (png() + b"\0" * (5 * 1024 * 1024), "at most 5 MB"),
    ],
)
def test_only_pictures_of_a_size_that_fits_are_kept(desk, data, said):
    refused = paste(desk, "a.png", data)
    assert refused.status_code == 400 and said in refused.json()["error"]["message"]


def test_a_picture_is_judged_by_its_bytes_and_not_its_name(desk):
    picture = paste(desk, "evil.html", png()).json()["picture"]
    assert picture["name"] == "evil.png" and picture["media_type"] == "image/png"


def test_pictures_sent_with_a_ticket_are_tied_to_it_once(desk):
    project = desk.project()
    ids = [paste(desk).json()["picture"]["id"] for _ in range(2)]
    asked = {"project_id": project["id"], "title": "Match this", "wanted": "Make it look like this.", "pictures": ids}
    made = desk.http.post("/api/tickets", json=asked)
    assert made.status_code == 200, made.text
    ticket = made.json()["ticket"]
    assert [p["id"] for p in ticket["pictures"]] == ids
    assert desk.view(ticket["id"])["pictures"][0]["url"] == f"/api/pictures/{ids[0]}"
    again = desk.http.post("/api/tickets", json=asked | {"title": "Again", "pictures": ids[:1]})
    assert again.status_code == 400 and "sent already" in again.json()["error"]["message"]


def test_a_ticket_takes_at_most_six_pictures(desk):
    project = desk.project()
    ids = [paste(desk).json()["picture"]["id"] for _ in range(7)]
    asked = {"project_id": project["id"], "title": "Too many", "wanted": "Look.", "pictures": ids}
    refused = desk.http.post("/api/tickets", json=asked)
    assert refused.status_code == 400 and "at most 6" in refused.json()["error"]["message"]
    assert desk.http.get("/api/tickets").json()["tickets"] == []  # nothing was half made


def test_a_comment_keeps_its_pictures_apart_from_the_tickets(desk):
    ticket = desk.ticket(desk.project()["id"], start=False)
    first, second = (paste(desk).json()["picture"]["id"] for _ in range(2))
    said = desk.http.post(f"/api/tickets/{ticket['id']}/comments", json={"body": "See this.", "pictures": [first]})
    assert said.status_code == 200, said.text
    desk.http.post(f"/api/tickets/{ticket['id']}/comments", json={"body": "And this.", "pictures": [second]})
    view = desk.view(ticket["id"])
    assert view["pictures"] == []
    assert [[p["id"] for p in c["pictures"]] for c in view["comments"]] == [[first], [second]]


def test_the_agent_is_told_of_the_pictures_and_can_fetch_them(desk):
    project = desk.project()
    ticket = desk.ticket(project["id"], start=False)
    kept = paste(desk).json()["picture"]["id"]
    other = desk.ticket(project["id"], title="Another", start=False)
    elsewhere = paste(desk).json()["picture"]["id"]
    desk.http.post(f"/api/tickets/{ticket['id']}/comments", json={"body": "See this.", "pictures": [kept]})
    desk.http.post(f"/api/tickets/{other['id']}/comments", json={"body": "Not yours.", "pictures": [elsewhere]})
    session = {"ticket_id": ticket["id"], "branch": "factory/x"}
    shown = sessions.ticket(desk.store, session)
    assert [p["id"] for p in shown["comments"][0]["pictures"]] == [kept]
    assert sessions.picture(desk.store, session, kept)["name"] == "Screenshot 1.png"
    with pytest.raises(Refused):  # another ticket's picture is none of this session's business
        sessions.picture(desk.store, session, elsewhere)


def test_a_picture_pasted_and_never_sent_is_removed_the_next_day(desk):
    old = paste(desk).json()["picture"]["id"]
    with desk.store.write() as conn:
        conn.execute("UPDATE owner_pictures SET created_at = '2020-01-01T00:00:00Z' WHERE id = ?", (old,))
    paste(desk)
    assert desk.http.get(f"/api/pictures/{old}").status_code == 404
