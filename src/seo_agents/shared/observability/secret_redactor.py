"""SecretRedactor: remove credentials from text before it is written to the run log or sent to Langfuse.

Two rules, both applied to every string of an event:

    1. the VALUE of every environment variable whose NAME looks like a secret (one of its '_'-separated words is
       KEY, TOKEN, SECRET, PASSWORD or CREDENTIAL: OPENROUTER_API_KEY yes, SEO_KEYWORD_MARKET and
       OPENROUTER_MAX_TOKENS no) is replaced by '[REDACTED:<NAME>]';
    2. well-known token shapes (GitHub tokens, OpenRouter / OpenAI style keys, Langfuse keys, 'Bearer ...' headers)
       are replaced by '[REDACTED]' even when they are not in the environment.

The run log holds prompts, tool inputs and error messages, so anything a tool or model saw could otherwise end up in
it. The log is also what the LLM judge reads; a secret must never travel that far.
"""

import os
import re

SECRET_NAME_WORDS = {'KEY', 'APIKEY', 'TOKEN', 'SECRET', 'PASSWORD', 'CREDENTIAL', 'CREDENTIALS'}
MINIMUM_SECRET_LENGTH = 8   # shorter values ('1', 'true', 'en') are settings, not secrets
REDACTED = '[REDACTED]'

TOKEN_PATTERNS = (
    re.compile(r'\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b'),          # GitHub tokens
    re.compile(r'\bgithub_pat_[A-Za-z0-9_]{20,}\b'),                      # GitHub fine-grained tokens
    re.compile(r'\bsk-(?:or-|lf-|ant-|proj-)?[A-Za-z0-9_-]{16,}\b'),      # OpenRouter / Langfuse / OpenAI style secret keys
    re.compile(r'\bpk-lf-[A-Za-z0-9_-]{16,}\b'),                          # Langfuse public keys
    re.compile(r'(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{16,}'),                # Authorization: Bearer <token>
)


def looks_like_secret_name(name):
    """True when one whole word of the name is a secret word ('KEY' in MY_API_KEY, not the 'KEY' inside KEYWORD)."""
    return any(word in SECRET_NAME_WORDS for word in re.split(r'[^A-Z0-9]+', name.upper()))


class SecretRedactor:
    """`SecretRedactor().redact(value)` -> the same str / dict / list with every secret replaced."""

    def __init__(self, environment=None, extra_secrets=()):
        """environment: the mapping to read secret values from (default os.environ, read once here);
        extra_secrets: more literal values to hide."""
        environment = os.environ if environment is None else environment
        named = {name: value for name, value in environment.items()
                 if looks_like_secret_name(name) and len(str(value)) >= MINIMUM_SECRET_LENGTH}
        # Longest first, so a secret that contains another one is replaced as a whole.
        self.named_secrets = sorted(named.items(), key=lambda item: len(item[1]), reverse=True)
        self.extra_secrets = [str(value) for value in extra_secrets if len(str(value)) >= MINIMUM_SECRET_LENGTH]

    def redact_text(self, text):
        for name, value in self.named_secrets:
            if value in text:
                text = text.replace(value, '[REDACTED:' + name + ']')
        for value in self.extra_secrets:
            if value in text:
                text = text.replace(value, REDACTED)
        for pattern in TOKEN_PATTERNS:
            text = pattern.sub(REDACTED, text)
        return text

    def redact(self, value):
        """Strings are redacted; dicts (keys and values), lists and tuples are walked; anything else is returned as is."""
        if isinstance(value, str):
            return self.redact_text(value)
        if isinstance(value, dict):
            return {self.redact(key) if isinstance(key, str) else key: self.redact(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.redact(item) for item in value]
        return value

    def contains_secret(self, text):
        """True when redacting `text` would change it (used by the secret-leak evaluator)."""
        return self.redact_text(text) != text
