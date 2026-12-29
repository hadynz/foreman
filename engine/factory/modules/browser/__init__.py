from factory.auth import Refused
from factory.modules import Module, Setting


def needs(engine, conn):
    if problem := engine.agents.browser_refusal():
        return [problem]
    if not engine.agents.containers:
        return ["Without containers, sessions use stand-in pictures and recordings."]
    return []


def state(engine, agent):
    from . import browser

    return browser.state(engine, agent)


def before_switch(engine, on):
    way = engine.agents.containers
    if not on and way and any(lock.locked() for lock in way.browser_locks.values()):
        raise Refused("module_locked", "Wait for the browser command to finish, then try again.", 409)


async def switched(engine, on):
    way = engine.agents.containers
    if way and way.problem is None:
        if on:
            await way.check_browser()
        else:
            for browser in list(way.browsers):
                await way.end_browser(browser)


async def tend(engine):
    way = engine.agents.containers
    if way.browser_problem is not None:
        await way.check_browser()
    await way.idle_browsers()


MODULE = Module(
    "browser",
    "Evidence browser",
    "Take pictures and recordings of web pages from a session.",
    routes=("/session-api/browser",),
    commands=("screenshot", "record", "browser"),
    settings={
        "browser_memory_mb": Setting(
            1024,
            "memory",
            "The most memory a session's evidence browser may use, in megabytes, with no swap beyond it. "
            "A browser that runs out fails one picture, and the agent's turn carries on.",
            "Settings, Limits",
        ),
    },
    image="FACTORY_BROWSER_IMAGE",
    needs=needs,
    browser_state=state,
    before_switch=before_switch,
    switched=switched,
    tend=tend,
)
