"""Remove machine-local absolute paths (the checkout folder, /tmp) from report text before it is committed."""

import re

TMP_PATH = re.compile(r"(?:/private)?/tmp/[A-Za-z0-9._@+-]+(?:/[A-Za-z0-9._@+-]+)*")


def scrub_paths(text, roots=()):
    """Remove machine-local absolute paths (checkout dirs, /tmp) from anything committed."""
    for root in sorted({r.rstrip("/") for r in roots if r}, key=len, reverse=True):
        text = text.replace(root + "/", "").replace(root, ".")
    return TMP_PATH.sub("<tmp>", text)
