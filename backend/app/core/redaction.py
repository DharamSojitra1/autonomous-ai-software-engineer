"""Best-effort redaction of likely secrets in repository text.

This is a defence-in-depth control for text returned by repository tools (and,
later, sent to an LLM). It is pattern based, so it will miss some secrets and
may occasionally redact harmless text. It is not a substitute for keeping
secrets out of repositories.
"""

import re

REDACTED = "[REDACTED]"

# Multi-line private key blocks. Replaced with a marker that keeps the original
# number of lines so that line numbers elsewhere in the file stay correct.
_PRIVATE_KEY_BLOCK = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.DOTALL,
)

# Well-known token formats. The whole match is replaced.
_TOKEN_PATTERNS = [
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),  # AWS access key ID
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),  # GitHub tokens
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}\b"),  # GitHub fine-grained PAT
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"),  # Slack tokens
    re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),  # Google API key
    re.compile(r"\bgsk_[A-Za-z0-9]{20,}\b"),  # Groq API key
    re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_\-]{20,}\b"),  # OpenAI / Anthropic style
]

# Quoted values assigned to secret-looking names, e.g. password = "hunter2hunter2".
# Only the value is replaced so the code structure stays readable.
_ASSIGNMENT_PATTERN = re.compile(
    r"""(?ix)
    (?P<key>[A-Za-z0-9_.\-]*(?:password|passwd|secret|api[_\-]?key|access[_\-]?key|token)
        [A-Za-z0-9_.\-]*["']?\s*[:=]\s*)
    (?P<quote>["'])(?P<value>[^"'\r\n]{8,})(?P=quote)
    """
)


# Characters that str.splitlines() treats as line boundaries.
_LINE_BREAKS = frozenset("\n\r\x0b\x0c\x1c\x1d\x1e\x85  ")


def _replace_private_key(match: re.Match[str]) -> str:
    breaks = "".join(ch for ch in match.group(0) if ch in _LINE_BREAKS)
    return "[REDACTED PRIVATE KEY]" + breaks


def redact_secrets(text: str) -> tuple[str, int]:
    """Return ``(redacted_text, redaction_count)``.

    Line count is preserved: redaction never adds or removes newlines.
    """
    count = 0

    text, n = _PRIVATE_KEY_BLOCK.subn(_replace_private_key, text)
    count += n

    for pattern in _TOKEN_PATTERNS:
        text, n = pattern.subn(REDACTED, text)
        count += n

    def _replace_assignment(match: re.Match[str]) -> str:
        if match.group("value") == REDACTED:
            return match.group(0)
        quote = match.group("quote")
        return f"{match.group('key')}{quote}{REDACTED}{quote}"

    redacted_text, n = _ASSIGNMENT_PATTERN.subn(_replace_assignment, text)
    # Do not count values that a token pattern already redacted.
    already = sum(
        1 for m in _ASSIGNMENT_PATTERN.finditer(text) if m.group("value") == REDACTED
    )
    count += n - already

    return redacted_text, count
