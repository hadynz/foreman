"""Telling a run of checks that never started apart from one that failed."""

import pytest

from factory import check_starts

# What GitHub said about the four checks of T-54 to T-57, as `CodeHost.checks_ran` reports them: each
# failed 6 seconds after it started, and none was given a runner.
BILLING = (
    "The job was not started because recent account payments have failed or your spending limit needs to be "
    "increased. Please check the 'Billing & plans' section in your settings"
)
NAMES = ("Engine tests", "Console build", "Lint and docs", "Images")
NEVER_STARTED = [
    {
        "name": name,
        "conclusion": "failure",
        "started_at": "2026-12-26T19:44:02Z",
        "completed_at": "2026-12-26T19:44:08Z",
        "ran_on": "GitHub Actions: ubuntu-latest",
        "runner": "",
        "said": BILLING,
    }
    for name in NAMES
]
FAILED = [{"name": name, "status": "completed", "conclusion": "failure", "url": ""} for name in NAMES]
# A real failure of the Engine tests this week: two minutes, on a runner.
RAN = {
    "name": "Engine tests",
    "conclusion": "failure",
    "started_at": "2026-12-26T14:01:40Z",
    "completed_at": "2026-12-26T14:03:43Z",
    "ran_on": "GitHub Actions: ubuntu-latest (runner GitHub Actions 7)",
    "runner": "GitHub Actions 7",
    "said": "",
}


def test_checks_given_no_runner_that_failed_within_seconds_never_started_and_give_githubs_reason():
    assert check_starts.never_started(FAILED, NEVER_STARTED) == BILLING  # the same words once, not four times


def test_checks_given_no_runner_that_failed_within_seconds_never_started_though_github_said_nothing():
    quiet = [check | {"said": ""} for check in NEVER_STARTED]
    assert check_starts.never_started(FAILED, quiet) == ""


def test_githubs_own_words_say_a_check_never_started_whatever_it_took():
    slow = [check | {"completed_at": "2026-12-26T19:49:08Z", "runner": None} for check in NEVER_STARTED]
    assert check_starts.never_started(FAILED, slow) == BILLING


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"runner": "GitHub Actions 7"}, "it was given a runner"),
        ({"runner": None, "said": ""}, "the host cannot say what it ran on"),
        ({"completed_at": "2026-12-26T19:46:02Z", "said": ""}, "it took two minutes"),
        ({"completed_at": "", "said": ""}, "its end is not known"),
    ],
)
def test_a_failed_check_that_may_have_run_is_a_real_failure(change, why):
    assert check_starts.never_started(FAILED, [check | change for check in NEVER_STARTED]) is None, why


def test_one_check_that_really_failed_makes_the_whole_run_a_real_failure():
    assert check_starts.never_started(FAILED, [RAN, *NEVER_STARTED[1:]]) is None


def test_a_failed_check_the_host_says_nothing_more_of_may_have_run():
    assert check_starts.never_started(FAILED, NEVER_STARTED[1:]) is None
    assert check_starts.never_started(FAILED, []) is None


def test_a_check_that_passed_does_not_make_the_others_have_run():
    passed = RAN | {"name": "Secret scan", "conclusion": "success"}
    assert check_starts.never_started(FAILED, [*NEVER_STARTED, passed]) == BILLING
