import asyncio

import pytest

from factory import outbox


def row(store, write_id: int) -> dict:
    with store.read() as conn:
        return dict(conn.execute("SELECT * FROM outbox WHERE id = ?", (write_id,)).fetchone())


def add(store, key: str = "k1", payload: dict | None = None) -> int:
    with store.write() as conn:
        return outbox.enqueue(conn, "greet", payload or {"to": "world"}, key)


class Handlers(dict):
    """One handler, `greet`, that records what it was asked to send."""

    def __init__(self, fail: Exception | None = None) -> None:
        self.sent: list[dict] = []
        self.fail = fail
        super().__init__(greet=self.greet)

    async def greet(self, payload: dict) -> None:
        if self.fail:
            raise self.fail
        self.sent.append(payload)


def test_a_write_is_saved_then_sent(store):
    handlers = Handlers()
    write_id = add(store)
    assert row(store, write_id)["state"] == "pending"

    assert asyncio.run(outbox.send(store, handlers, write_id)) == "sent"

    assert handlers.sent == [{"to": "world"}]
    assert row(store, write_id)["state"] == "sent" and row(store, write_id)["sent_at"]


def test_the_same_key_twice_makes_one_write_and_sends_once(store):
    handlers = Handlers()
    first = add(store, "same")
    second = add(store, "same", {"to": "someone else"})

    asyncio.run(outbox.send_due(store, handlers))
    asyncio.run(outbox.send_due(store, handlers))
    asyncio.run(outbox.send(store, handlers, first))

    assert first == second and handlers.sent == [{"to": "world"}]


def test_a_write_that_no_longer_makes_sense_is_dropped_with_its_reason(store):
    write_id = add(store)

    state = asyncio.run(outbox.send(store, Handlers(outbox.Drop("A newer one replaced it.")), write_id))

    assert state == "dropped"
    assert row(store, write_id)["last_error"] == "A newer one replaced it."


def test_a_failed_send_is_kept_and_tried_again_later(store):
    write_id = add(store)

    state = asyncio.run(outbox.send(store, Handlers(ConnectionError("no answer")), write_id))

    saved = row(store, write_id)
    assert state == "pending" and saved["attempts"] == 1 and "no answer" in saved["last_error"]
    assert saved["next_try_at"] > saved["created_at"]
    # It is not due yet, so a pass over due writes leaves it alone...
    handlers = Handlers()
    asyncio.run(outbox.send_due(store, handlers))
    assert handlers.sent == []
    # ...and once its time comes, it is sent.
    with store.write() as conn:
        conn.execute("UPDATE outbox SET next_try_at = '2000-01-01T00:00:00Z'")
    asyncio.run(outbox.send_due(store, handlers))
    assert handlers.sent == [{"to": "world"}] and row(store, write_id)["state"] == "sent"


def test_the_wait_grows_with_each_failed_try(store):
    write_id = add(store)
    waits = []
    for _ in range(3):
        asyncio.run(outbox.send(store, Handlers(ConnectionError("no answer")), write_id))
        waits.append(row(store, write_id)["next_try_at"])

    assert waits == sorted(waits) and len(set(waits)) == 3


def test_a_write_not_sent_within_an_hour_fails_and_is_never_sent(store):
    write_id = add(store)
    with store.write() as conn:
        conn.execute("UPDATE outbox SET created_at = '2000-01-01T00:00:00Z'")

    assert asyncio.run(outbox.send(store, Handlers(ConnectionError("no answer")), write_id)) == "failed"

    handlers = Handlers()
    assert asyncio.run(outbox.send(store, handlers, write_id)) == "failed"
    asyncio.run(outbox.send_due(store, handlers))
    assert handlers.sent == []


@pytest.mark.parametrize("state", ["sent", "dropped", "failed"])
def test_a_finished_write_is_left_alone(store, state):
    write_id = add(store)
    with store.write() as conn:
        conn.execute("UPDATE outbox SET state = ?", (state,))
    handlers = Handlers()

    assert asyncio.run(outbox.send(store, handlers, write_id)) == state
    assert handlers.sent == []
