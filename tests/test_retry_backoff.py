"""
Offline tests for src/embeddings/_retry.py::retry_with_backoff.

Pure logic, no external calls involved. time.sleep is patched so the
tests run instantly instead of actually waiting out the backoff delays.
"""

from unittest.mock import patch

from src.embeddings._retry import retry_with_backoff


def test_retry_returns_result_on_first_success():
    calls = {"n": 0}

    @retry_with_backoff(max_attempts=3, base_delay=0)
    def always_succeeds():
        calls["n"] += 1
        return "ok"

    with patch("src.embeddings._retry.time.sleep", return_value=None):
        result = always_succeeds()

    assert result == "ok"
    assert calls["n"] == 1
    print("PASS: succeeds on first attempt without retrying")


def test_retry_retries_then_succeeds():
    calls = {"n": 0}

    @retry_with_backoff(max_attempts=3, base_delay=0)
    def fails_once_then_succeeds():
        calls["n"] += 1
        if calls["n"] < 2:
            raise ValueError("transient")
        return "recovered"

    with patch("src.embeddings._retry.time.sleep", return_value=None) as fake_sleep:
        result = fails_once_then_succeeds()

    assert result == "recovered"
    assert calls["n"] == 2
    assert fake_sleep.call_count == 1
    print("PASS: retries once on failure then returns the successful result")


def test_retry_raises_after_max_attempts_exhausted():
    calls = {"n": 0}

    @retry_with_backoff(max_attempts=3, base_delay=0)
    def always_fails():
        calls["n"] += 1
        raise RuntimeError("persistent failure")

    with patch("src.embeddings._retry.time.sleep", return_value=None):
        try:
            always_fails()
            raised = False
        except RuntimeError:
            raised = True

    assert raised is True
    assert calls["n"] == 3
    print("PASS: propagates the exception after exhausting max_attempts")


def test_retry_uses_exponential_backoff_delays():
    @retry_with_backoff(max_attempts=4, base_delay=1.0)
    def always_fails():
        raise RuntimeError("fail")

    with patch("src.embeddings._retry.time.sleep", return_value=None) as fake_sleep:
        try:
            always_fails()
        except RuntimeError:
            pass

    delays = [call.args[0] for call in fake_sleep.call_args_list]
    assert delays == [1.0, 2.0, 4.0]
    print(
        "PASS: delay between retries doubles each attempt (exponential backoff):",
        delays,
    )


if __name__ == "__main__":
    test_retry_returns_result_on_first_success()
    test_retry_retries_then_succeeds()
    test_retry_raises_after_max_attempts_exhausted()
    test_retry_uses_exponential_backoff_delays()
    print("\nAll retry_with_backoff tests passed.")
