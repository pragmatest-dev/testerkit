"""``retry: {when: ...}`` picks which verdict is retried; ``on`` is refused (docs issues 7, 8).

All the cases run in one inner session.
"""

import pytest

from testerkit.models.test_config import RetryConfig
from tests.test_execution.inner_run import run_pytest

pytest_plugins = ["pytester"]

_INNER = """
    import pytest

    LIMIT = {"low": 0, "high": 2, "unit": "V"}
    attempts = {}

    def attempt(name):
        attempts[name] = attempts.get(name, 0) + 1
        return attempts[name]

    def act(name, kind, verify):
        attempt(name)
        if kind == "limit":
            verify("v", 9.0, limit=LIMIT)
        elif kind == "assert":
            assert False, "no"
        elif kind == "error":
            raise OSError("no answer")
        elif kind == "empty":
            verify("v", None, limit=LIMIT)
        elif kind == "empty_then_limit":
            verify("v", None, limit=LIMIT)
            verify("w", 9.0, limit=LIMIT)

    KINDS = ["limit", "assert", "error", "empty", "empty_then_limit"]

    @pytest.mark.testerkit_retry(max_retries=1, when="failed")
    @pytest.mark.parametrize("kind", KINDS)
    def test_failed(kind, verify):
        act(f"failed-{kind}", kind, verify)

    @pytest.mark.testerkit_retry(max_retries=1, when="errored")
    @pytest.mark.parametrize("kind", KINDS)
    def test_errored(kind, verify):
        act(f"errored-{kind}", kind, verify)

    @pytest.mark.testerkit_retry(max_retries=1)
    @pytest.mark.parametrize("kind", KINDS)
    def test_both(kind, verify):
        act(f"both-{kind}", kind, verify)

    @pytest.fixture
    def unready(request):
        attempt(request.node.name)
        assert False, "not ready"

    @pytest.mark.testerkit_retry(max_retries=1, when="failed")
    def test_setup_failed(unready):
        pass

    @pytest.mark.testerkit_retry(max_retries=1, when="errored")
    def test_setup_errored(unready):
        pass

    @pytest.mark.testerkit_retry(max_retries=2)
    def test_reading_arrives(verify):
        verify("v", None if attempt("late") == 1 else 1.0, limit=LIMIT)

    def test_counts():
        retried = {name for name, count in attempts.items() if count == 2}
        assert retried == {
            "failed-limit", "failed-assert",
            "errored-error", "errored-empty",
            "both-limit", "both-assert", "both-error", "both-empty",
            "late", "errored-empty_then_limit", "both-empty_then_limit",
            "test_setup_errored",
        }
"""


def test_when_picks_the_verdict_that_is_retried(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(_INNER)
    result = run_pytest(pytester, "-p", "no:randomly")
    # An empty reading that is left after the last attempt fails the test for pytest too.
    result.assert_outcomes(passed=1 + 1, failed=15, errors=2)
    result.stdout.fnmatch_lines(["*12 rerun*"])


@pytest.mark.parametrize("data", [{"on": ["TimeoutError"]}, {True: ["TimeoutError"]}])
def test_on_is_refused_naming_when(data: dict) -> None:
    with pytest.raises(ValueError, match="use `when: failed`"):
        RetryConfig.model_validate(data)


def test_any_other_word_is_refused() -> None:
    with pytest.raises(ValueError, match="'failed' or 'errored'"):
        RetryConfig.model_validate({"when": "always"})
