from factory.readiness import Facts, readiness, ready_to_ship


def by_key(facts: Facts) -> dict:
    return {item.key: item for item in readiness(facts)}


def test_a_fresh_install_is_missing_everything():
    items = readiness(Facts())

    assert [item.key for item in items] == ["owner", "agent_account", "project", "ticket_source", "reachable"]
    assert not any(item.ok for item in items)
    assert not ready_to_ship(items)


def test_only_an_owner_an_account_and_a_project_block_the_first_ticket():
    blocking = [item.key for item in readiness(Facts()) if item.blocks]

    assert blocking == ["owner", "agent_account", "project"]


def test_ready_once_the_three_blocking_facts_hold():
    facts = Facts(owner_claimed=True, accounts_answering=1, projects_on_a_code_host=1)

    assert ready_to_ship(readiness(facts))
    assert not by_key(facts)["ticket_source"].ok and not by_key(facts)["reachable"].ok


def test_each_fact_moves_only_its_own_item():
    assert by_key(Facts(owner_claimed=True))["owner"].ok
    assert by_key(Facts(accounts_answering=2))["agent_account"].ok
    assert by_key(Facts(projects_on_a_code_host=1))["project"].ok
    assert by_key(Facts(outside_ticket_sources=1))["ticket_source"].ok
    assert by_key(Facts(reachable_from_outside=True))["reachable"].ok
    assert sum(item.ok for item in readiness(Facts(owner_claimed=True))) == 1


def test_every_item_says_how_to_fix_it():
    for item in readiness(Facts()):
        assert item.fix.endswith(".") and len(item.fix) > 20
