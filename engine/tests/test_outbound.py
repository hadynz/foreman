"""An event leaves the factory only as a signed snapshot, through the outbox."""

import asyncio
import hashlib
import hmac
import json
from functools import partial

import httpx
import pytest

from factory import notify, outbound, outbox, work
from factory.auth import Refused

URL = "https://receiver.example/events"


def _writes(store):
    with store.read() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM outbox WHERE kind = 'event' ORDER BY id")]


def test_an_address_sees_only_its_kinds_and_a_snapshot_of_the_ticket(desk):
    project = desk.project()
    with desk.store.write() as conn:
        secret = outbound.add(conn, URL, ["question", "ticket_state"])
    ticket = desk.ticket(project["id"], wanted="Keep these instructions private.")
    with desk.store.write() as conn:
        work.set_state(conn, ticket["id"], "working")
        work.set_state(conn, ticket["id"], "working")
        notify.about(conn, "question", ticket["id"], "Session output with a secret")
        notify.about(conn, "stopped", ticket["id"])
        work.set_state(conn, ticket["id"], "needs_owner")
        listing = outbound.listing(conn)

    assert secret and secret not in json.dumps(listing)
    assert listing["kinds"].keys() == listing["previews"].keys() == {*notify.KINDS, "ticket_state"}
    writes = _writes(desk.store)
    assert secret not in str(writes) and "private" not in str(writes) and "Session output" not in str(writes)
    bodies = [json.loads(row["payload"])["body"] for row in writes]
    assert [(body["kind"], body["state"]) for body in bodies] == [
        ("ticket_state", "working"),
        ("question", "working"),
        ("ticket_state", "needs_owner"),
    ]
    question = bodies[1]
    assert question.keys() == listing["previews"]["question"].keys()
    assert question == {
        "kind": "question",
        "at": question["at"],
        "key": ticket["key"],
        "title": ticket["title"],
        "project": project["name"],
        "repository": project["repos"][0]["host_ref"],
        "state": "working",
        "sentence": notify.KINDS["question"],
        "path": f"/tickets/{ticket['id']}",
    }


def test_a_rolled_back_move_sends_nothing(desk):
    ticket = desk.ticket(desk.project()["id"])
    with desk.store.write() as conn:
        outbound.add(conn, URL, ["ticket_state"])
    with pytest.raises(RuntimeError), desk.store.write() as conn:
        work.set_state(conn, ticket["id"], "working")
        raise RuntimeError("rollback")
    assert not _writes(desk.store)


def test_each_address_has_its_own_signature_and_no_redirects_are_followed(desk, monkeypatch):
    project = desk.project()
    repo_id = project["repos"][0]["id"]
    seen = []
    with desk.store.write() as conn:
        keys = {url: outbound.add(conn, url, ["image"]) for url in (URL, URL + "/two")}
        notify.add(conn, "image", None, "Private title", "Private output", link="/setup/projects/1", repo_id=repo_id)

    async def receive(request):
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(307, headers={"Location": "https://elsewhere.example/"})
        return httpx.Response(204)

    monkeypatch.setattr(outbound, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(receive)))
    asyncio.run(outbound.due(desk.engine))
    assert len(seen) == len(set(keys.values())) == 2
    for request in seen:
        assert request.method == "POST" and request.headers["content-type"] == "application/json"
        signature = hmac.new(keys[str(request.url)].encode(), request.content, hashlib.sha256).hexdigest()
        assert request.headers["X-Foreman-Signature"] == "sha256=" + signature
        assert b"Private" not in request.content
        assert json.loads(request.content)["path"] == f"/setup/projects/{project['id']}"
    first, second = _writes(desk.store)
    assert first["state"] == "pending" and first["attempts"] == 1 and first["next_try_at"] > first["created_at"]
    assert second["state"] == "sent"
    with desk.store.read() as conn:
        failed, sent = outbound.listing(conn)["addresses"]
    assert failed["last_at"] and "307" in failed["last_outcome"]
    assert sent["last_at"] and "204" in sent["last_outcome"]


def test_removing_and_readding_an_address_never_replays_old_events(store):
    with store.write() as conn:
        outbound.add(conn, URL, ["image"])
        notify.add(conn, "image", None, "failed")
        outbound.remove(conn, outbound.listing(conn)["addresses"][0]["id"])
        outbound.add(conn, URL, ["image"])
    [row] = _writes(store)
    assert asyncio.run(outbox.send(store, {"event": lambda p: outbound.send(store, p)}, row["id"])) == "dropped"


@pytest.mark.parametrize(
    "url",
    [
        "",
        "bad",
        "file:///tmp",
        "https://user:password@example.com",
        "https://bad:port",
        "https://bad:70000",
        "https://xn--bad.com/",
        "https://space in host.example/",
        "http://example.com",
        "https://site/#part",
        "http://localhost.example/",
    ],
)
def test_refuse_bad_addresses(store, url):
    with store.write() as conn, pytest.raises(Refused):
        outbound.add(conn, url, ["approval"])


def test_loopback_receiver_and_address_validation(store):
    with store.write() as conn:
        for kinds in ([], ["unknown"]):
            with pytest.raises(Refused):
                outbound.add(conn, URL, kinds)
        outbound.add(conn, "http://127.0.0.1:8080", ["approval"])
        with pytest.raises(Refused):
            outbound.add(conn, "http://127.0.0.1:8080", ["question"])


def test_a_slow_receiver_cannot_hold_up_the_loop_or_get_overlapping_retries(desk, monkeypatch):
    seen = []
    started, finish = asyncio.Event(), asyncio.Event()

    async def receiver(request):
        seen.append(request)
        if len(seen) == 1:
            started.set()
            await finish.wait()
            raise httpx.ConnectError("sensitive details")
        return httpx.Response(200)

    async def run():
        # A tick must finish even though the receiver has not replied yet.
        await asyncio.wait_for(desk.engine.tick(), 2)
        await asyncio.wait_for(started.wait(), 2)
        await outbound.due(desk.engine)
        assert len(seen) == 1
        finish.set()
        await asyncio.gather(*desk.engine.beside)
        [failed] = _writes(desk.store)
        assert failed["state"] == "pending" and "sensitive" not in failed["last_error"]
        with desk.store.write() as conn:
            [address] = outbound.listing(conn)["addresses"]
            assert "ConnectError" in address["last_outcome"] and "sensitive" not in address["last_outcome"]
            conn.execute("UPDATE outbox SET next_try_at = '2000-01-01T00:00:00Z' WHERE id = ?", (failed["id"],))
        await outbound.due(desk.engine)

    with desk.store.write() as conn:
        outbound.add(conn, URL, ["image"])
        notify.add(conn, "image", None, "failed")
    monkeypatch.setattr(outbound, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(receiver)))
    asyncio.run(run())
    first, retry = seen
    assert first.content == retry.content
    assert first.headers["X-Foreman-Signature"] == retry.headers["X-Foreman-Signature"]
    [sent] = _writes(desk.store)
    assert sent["state"] == "sent" and sent["attempts"] == 2


def test_a_transport_configuration_error_is_reported_without_its_details(desk, monkeypatch):
    def misconfigured(**kwargs):
        raise ImportError("Private network configuration")

    with desk.store.write() as conn:
        outbound.add(conn, URL, ["image"])
        notify.add(conn, "image", None, "failed")
    monkeypatch.setattr(outbound, "AsyncClient", misconfigured)
    asyncio.run(outbound.due(desk.engine))
    [row] = _writes(desk.store)
    with desk.store.read() as conn:
        [address] = outbound.listing(conn)["addresses"]
    assert row["state"] == "pending" and "Private" not in row["last_error"]
    assert address["last_at"] and "ImportError" in address["last_outcome"] and "Private" not in address["last_outcome"]
