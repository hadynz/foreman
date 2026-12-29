"""Reading the failing tests and their error output from a failed check's log."""

from factory import check_failures

# The end of an Engine tests job's log, as GitHub Actions gives it: each line stamped, with groups.
PYTEST_LOG = """\
2026-12-26T14:01:02.1000000Z ##[group]Run uv run pytest -q -n auto --durations=15
2026-12-26T14:01:02.1000001Z uv run pytest -q -n auto --durations=15
2026-12-26T14:01:02.1000003Z ##[endgroup]
2026-12-26T14:03:40.0000000Z ........................................F............................... [ 80%]
2026-12-26T14:03:42.5000000Z =================================== FAILURES ===================================
2026-12-26T14:03:42.5000001Z _____________________________ test_a_follow_up _____________________________
2026-12-26T14:03:42.5000006Z     def test_a_follow_up(live):
2026-12-26T14:03:42.5000008Z >       assert live.wait(ticket["id"], "working")["kind"] == "follow_up"
2026-12-26T14:03:42.5000009Z E       TimeoutError: ticket 3 never reached working within 10s
2026-12-26T14:03:42.5000011Z tests/test_classification.py:212: TimeoutError
2026-12-26T14:03:42.5000012Z ==================================== ERRORS ====================================
2026-12-26T14:03:42.5000013Z ___________________ ERROR at setup of test_a_machine_joins ___________________
2026-12-26T14:03:42.5000014Z E       FileNotFoundError: ssh-keygen
2026-12-26T14:03:42.6000000Z ============================= slowest 15 durations =============================
2026-12-26T14:03:42.6000001Z 9.81s call     tests/test_ship.py::test_a_ticket_ships
2026-12-26T14:03:42.7000000Z =========================== short test summary info ============================
2026-12-26T14:03:42.7000001Z FAILED tests/test_classification.py::test_a_follow_up - TimeoutError: ticket 3
2026-12-26T14:03:42.7000002Z ERROR tests/test_machines.py::test_a_machine_joins - FileNotFoundError: ssh-keygen
2026-12-26T14:03:42.7000003Z 1 failed, 1179 passed, 1 error in 160.12s (0:02:40)
2026-12-26T14:03:42.9000000Z ##[error]Process completed with exit code 1.
2026-12-26T14:03:43.0000000Z Post job cleanup.
"""


def test_a_pytest_log_gives_each_failing_test_and_its_error_output():
    read = check_failures.read(PYTEST_LOG)

    assert read["tests"] == [
        "tests/test_classification.py::test_a_follow_up",
        "tests/test_machines.py::test_a_machine_joins",
    ]
    assert read["more"] == 0
    output = read["output"]
    assert output.startswith("=" * 35 + " FAILURES")
    assert "E       TimeoutError: ticket 3 never reached working within 10s" in output
    assert "E       FileNotFoundError: ssh-keygen" in output
    assert output.endswith("1 failed, 1179 passed, 1 error in 160.12s (0:02:40)")
    # Only what the check printed about its failure: no stamps, no groups, no slowest tests, nothing after it.
    assert "2026-12-26T" not in output and "##[group]" not in output
    assert "test_a_ticket_ships" not in output and "Post job cleanup" not in output


def test_node_and_browser_test_runners_name_their_failing_tests_too():
    log = (
        "\x1b[31mnot ok 3 - the module build # took 4s\x1b[0m\n"
        "  ✖ opens in chromium (12.3ms)\n"
        "  ✘  1 [chromium] › bench.spec.ts:3:1 › the bench (1.2s)\n"
        "  ✖ opens in chromium (12.3ms)\n"  # the spec reporter names a failure again at its end
    )
    assert check_failures.read(log)["tests"] == [
        "the module build",
        "opens in chromium",
        "1 [chromium] › bench.spec.ts:3:1 › the bench",
    ]


def test_a_log_naming_no_test_keeps_the_actual_end_including_cleanup():
    log = "\n".join(f"line {n}" for n in range(200))
    log += "\n##[error]Process completed with exit code 2.\nPost job cleanup."
    read = check_failures.read(log)
    assert read["tests"] == []
    lines = read["output"].split("\n")
    assert lines == log.splitlines()[-20:]


def test_an_empty_log_gives_nothing():
    assert check_failures.read("") == {"tests": [], "more": 0, "output": ""}
    assert check_failures.read(None) == {"tests": [], "more": 0, "output": ""}


def test_long_output_and_many_failing_tests_are_cut_to_what_an_agent_can_read():
    failures = "\n".join(f"E   AssertionError: {n}" for n in range(2000))
    names = "\n".join(f"FAILED tests/test_x.py::test_{n} - AssertionError" for n in range(30))
    log = f"{'=' * 10} FAILURES {'=' * 10}\n{failures}\n{'=' * 10} short test summary info {'=' * 10}\n{names}\n"
    log += "30 failed in 9.00s\n"

    read = check_failures.read(log)

    assert len(read["tests"]) == check_failures.MOST_TESTS and read["more"] == 10
    assert len(read["output"]) <= check_failures.MOST_OUTPUT
    assert read["output"].startswith("=" * 10 + " FAILURES") and read["output"].endswith("30 failed in 9.00s")
    assert "lines left out) ..." in read["output"]


def test_an_early_error_survives_a_passing_summary_and_the_tail_is_masked():
    first = "RuntimeError: Event loop is closed"
    log = f"setup\n{first}\n" + "work\n" * 80
    log += "749 passed\nAPI_TOKEN=made-up\nAuthorization: Bearer example\n##[error]Exit 1\ncleanup"
    output = check_failures.read(log)["output"]
    assert output.startswith(first + "\n...\n") and output.count(first) == 1
    assert len(output.splitlines()) == 22 and output.endswith("##[error]Exit 1\ncleanup")
    assert "749 passed" in output and "made-up" not in output and "example" not in output
