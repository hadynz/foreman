"""Owner-only management and the public contract a receiver relies on."""

from factory import docs, notify

ROUTE = "/api/event-addresses"


def test_new_install_has_integration_tables(store):
    with store.read() as conn:
        tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"api_tokens", "event_addresses"} <= tables


def test_address_management_needs_the_owner(client):
    assert client.get(ROUTE).status_code == 401
    assert client.post(ROUTE, json={"url": "https://example.org", "kinds": ["merged"]}).status_code == 401
    assert client.delete(f"{ROUTE}/1").status_code == 401


def test_preview_every_kind_and_disclose_the_key_only_once(owner_client):
    response = owner_client.get(ROUTE)
    assert response.status_code == 200
    page = response.json()
    assert set(page["kinds"]) == set(page["previews"]) == {*notify.KINDS, "ticket_state"}
    for kind, body in page["previews"].items():
        assert body["kind"] == kind
        assert set(body) == {"kind", "at", "key", "title", "project", "repository", "state", "sentence", "path"}
        assert body["path"].startswith("/")
    data = {"url": "https://example.org/events", "kinds": ["merged"]}
    created = owner_client.post(ROUTE, json=data)
    assert created.status_code == 200
    assert created.headers["cache-control"] == "no-store"
    key = created.json()["secret"]
    listed = owner_client.get(ROUTE)
    assert key and key not in listed.text
    [address] = listed.json()["addresses"]
    assert address == {**data, "id": address["id"], "last_at": None, "last_outcome": None}
    assert owner_client.delete(f"{ROUTE}/{address['id']}").is_success
    assert owner_client.get(ROUTE).json()["addresses"] == []


def test_event_reference_lists_each_preview():
    page = docs.generated()["docs/reference/events.md"]
    for kind in (*notify.KINDS, "ticket_state"):
        assert f'"kind": "{kind}"' in page


def test_example_receiver_rejects_a_wrong_signature_and_accepts_a_real_delivery(desk):
    import asyncio
    import runpy
    import threading
    from http.server import HTTPServer

    import httpx

    receiver = runpy.run_path(str(docs.ROOT / "examples/receive_events.py"))
    seen = []
    with HTTPServer(("127.0.0.1", 0), receiver["handler"]("temporary", seen.append)) as server:
        url = f"http://127.0.0.1:{server.server_port}/events"
        reply = desk.http.post(ROUTE, json={"url": url, "kinds": ["question"]})
        key = reply.json()["secret"]
        server.RequestHandlerClass = receiver["handler"](key, seen.append)
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            from factory import outbound

            bad = httpx.post(url, json={}, headers={"X-Foreman-Signature": "sha256=" + "0" * 64})
            assert bad.status_code == 403 and not seen
            ticket = desk.ticket(desk.project()["id"])
            with desk.store.write() as conn:
                notify.about(conn, "question", ticket["id"], "Never copy this from a session")
            asyncio.run(outbound.due(desk.engine))
            [received] = seen
            assert received["key"] == ticket["key"]
            assert received["kind"] == "question"
            assert "Never copy" not in str(received)
            assert "204" in desk.http.get(ROUTE).json()["addresses"][0]["last_outcome"]
        finally:
            server.shutdown()
            thread.join()
