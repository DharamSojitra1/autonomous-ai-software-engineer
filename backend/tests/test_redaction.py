from pathlib import Path

import pytest

from app.core.redaction import REDACTED, redact_secrets
from app.services.repository_service import (
    read_repository_file,
    read_repository_file_lines,
    search_repository_code,
)

FAKE_AWS_KEY = "AKIA" + "ABCDEFGHIJKLMNOP"
FAKE_GITHUB_TOKEN = "ghp_" + "a" * 36
FAKE_GROQ_KEY = "gsk_" + "b" * 32


@pytest.mark.parametrize(
    "secret",
    [FAKE_AWS_KEY, FAKE_GITHUB_TOKEN, FAKE_GROQ_KEY, "sk-" + "c" * 40, "AIza" + "d" * 35],
)
def test_known_token_formats_are_redacted(secret: str):
    text, count = redact_secrets(f"value = {secret}\n")

    assert secret not in text
    assert REDACTED in text
    assert count == 1


def test_secret_assignment_keeps_key_and_redacts_value():
    text, count = redact_secrets('DB_PASSWORD = "correct-horse-battery"\n')

    assert text == f'DB_PASSWORD = "{REDACTED}"\n'
    assert count == 1


def test_short_or_unrelated_values_are_not_redacted():
    source = 'name = "example"\npassword = "short"\nprint("hello world")\n'

    text, count = redact_secrets(source)

    assert text == source
    assert count == 0


def test_token_inside_secret_assignment_counted_once():
    text, count = redact_secrets(f'api_key = "{FAKE_GROQ_KEY}"\n')

    assert FAKE_GROQ_KEY not in text
    assert count == 1


def test_private_key_block_redacted_and_line_count_preserved():
    source = (
        "before\n"
        "-----BEGIN RSA PRIVATE KEY-----\n"
        "MIIEowIBAAKCAQEA\n"
        "abcdefghijklmnop\n"
        "-----END RSA PRIVATE KEY-----\n"
        "after\n"
    )

    text, count = redact_secrets(source)

    assert "MIIEowIBAAKCAQEA" not in text
    assert count == 1
    assert len(text.splitlines()) == len(source.splitlines())
    assert text.splitlines()[-1] == "after"


def test_private_key_block_with_crlf_keeps_line_numbers():
    source = "a\r\n-----BEGIN PRIVATE KEY-----\r\nxyz\r\n-----END PRIVATE KEY-----\r\nb\r\n"

    text, _ = redact_secrets(source)

    assert len(text.splitlines()) == len(source.splitlines())
    assert text.splitlines()[-1] == "b"


def test_read_repository_file_redacts_secrets(tmp_path: Path):
    (tmp_path / "settings.py").write_text(f"KEY = '{FAKE_AWS_KEY}'\n", encoding="utf-8")

    content = read_repository_file(tmp_path, "settings.py")

    assert FAKE_AWS_KEY not in content


def test_search_does_not_leak_secrets(tmp_path: Path):
    (tmp_path / "config.py").write_text(
        f"GITHUB_TOKEN = '{FAKE_GITHUB_TOKEN}'\n", encoding="utf-8"
    )

    by_name = search_repository_code(tmp_path, "GITHUB_TOKEN")
    by_value = search_repository_code(tmp_path, FAKE_GITHUB_TOKEN)

    assert len(by_name) == 1
    assert FAKE_GITHUB_TOKEN not in by_name[0]["text"]
    assert by_value == []


def test_line_range_reports_redactions_in_slice_only(tmp_path: Path):
    (tmp_path / "app.py").write_text(
        f"import os\nKEY = '{FAKE_AWS_KEY}'\nprint('ok')\n", encoding="utf-8"
    )

    secret_slice = read_repository_file_lines(tmp_path, "app.py", start_line=2, end_line=2)
    clean_slice = read_repository_file_lines(tmp_path, "app.py", start_line=3, end_line=3)

    assert FAKE_AWS_KEY not in secret_slice.content
    assert secret_slice.redactions == 1
    assert clean_slice.redactions == 0
