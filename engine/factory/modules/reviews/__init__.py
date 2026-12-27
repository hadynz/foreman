from factory.modules import Module, Setting


def needs(engine, conn):
    if not conn.execute("SELECT 1 FROM accounts WHERE last_check_ok = 1").fetchone():
        return ["Add an agent account that passes its check."]
    return []


async def due(engine):
    from . import reviews

    await reviews.due(engine)


async def before_turn(engine, ticket_id, place, workdir, env):
    from . import reviews

    await reviews.write_report(engine, ticket_id, place, workdir, env)


def overview(conn):
    from . import reviews

    return {"suggested": reviews.suggested(conn)}


def completed(conn, ticket_id):
    from factory import notify

    drafts = conn.execute("SELECT count(*) FROM tickets WHERE parent_id = ?", (ticket_id,)).fetchone()[0]
    words = f"It suggests {drafts} ticket{'' if drafts == 1 else 's'}. None is started until you start it."
    notify.about(conn, "review", ticket_id, words if drafts else "It suggests no tickets.")


MODULE = Module(
    "reviews",
    "Run review",
    "Ask an agent to review recent work and suggest draft tickets.",
    routes=("/api/reviews",),
    settings={
        "review_on": Setting(
            False,
            "switch",
            "Whether a run review starts by itself once a day. It is off unless you turn it on, "
            "because it spends tokens.",
            "Run review",
        ),
        "review_hour": Setting(
            6, "hour", "The hour of the day the daily run review starts, on the factory's clock.", "Run review"
        ),
        "review_pick": Setting(
            None, "pick", "An exact pick for Run Review. Leave it empty to use Hard.", "Run review"
        ),
    },
    tickets=("review",),
    notifications={"review": "A run review finished"},
    needs=needs,
    background=due,
    before_turn=before_turn,
    overview=overview,
    completed=completed,
)
