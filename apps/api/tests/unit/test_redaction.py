from clawstack.observability.redaction import REDACTED, redact, redact_text


def test_sensitive_keys_are_masked_recursively() -> None:
    data = {
        "api_key": "abc",
        "nested": [{"password": "x", "Authorization": "Bearer y"}],
        "input_tokens": 12,
        "access_token": "t",
        "name": "ok",
    }
    assert redact(data) == {
        "api_key": REDACTED,
        "nested": [{"password": REDACTED, "Authorization": REDACTED}],
        "input_tokens": 12,
        "access_token": REDACTED,
        "name": "ok",
    }


def test_inline_credentials_are_masked() -> None:
    text = (
        "auth Bearer abcdefghijkl key sk-1234567890abcdef "
        "token cs_abcdefghijklmnopqrstu url postgresql://user:hunter2@db/x"
    )
    result = redact_text(text)
    assert "abcdefghijkl" not in result
    assert "sk-1234567890abcdef" not in result
    assert "cs_abcdefghijklmnopqrstu" not in result
    assert "hunter2" not in result
    assert "postgresql://user:" in result
