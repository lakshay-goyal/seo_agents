"""What a machine-local absolute path looks like in report text, in one place.

The reports are committed to the CLIENT's repository, so a path of the sandbox or of a developer machine
('/tmp/seo-agents/site/...', '/Users/ada/...', '/opt/seo_agents/src/...') must not survive into them. The bundle step
removes the checkout folder and /tmp paths (report_publishing/report_path_scrubber.py); the evaluators use the
patterns below to see whether anything was left.

    local_paths_in(text)        the distinct local paths found in `text`, in order of appearance
    is_local_absolute_path(p)   True when a file NAME (a bundle key) is itself such a path

A page URL such as '/home/pricing' would look like a home directory, so '/home/' and '/Users/' need at least two
more segments, and a path is only matched where it starts (not in the middle of a URL).
"""

import re

# Not preceded by a letter, digit, '.', ':', '/' or '-': so the '/tmp/' inside 'https://x.y/tmp/file' is not a match.
PATH_START = r'(?<![\w.:/-])'
SEGMENT = r'[A-Za-z0-9._@+-]+'
LOCAL_PATH_PATTERNS = (
    re.compile(PATH_START + r'(?:/private)?/tmp/' + SEGMENT + r'(?:/' + SEGMENT + r')*'),           # sandbox clone, temp files
    re.compile(PATH_START + r'/var/folders/' + SEGMENT + r'(?:/' + SEGMENT + r')*'),                 # macOS temp
    re.compile(PATH_START + r'/Users/' + SEGMENT + r'/' + SEGMENT + r'(?:/' + SEGMENT + r')*'),      # macOS home
    re.compile(PATH_START + r'/home/' + SEGMENT + r'/' + SEGMENT + r'(?:/' + SEGMENT + r')*'),       # Linux home
    re.compile(PATH_START + r'/root/' + SEGMENT + r'(?:/' + SEGMENT + r')*'),                        # container root home
    re.compile(PATH_START + r'/opt/seo_agents(?:/' + SEGMENT + r')*'),                               # the agent's own code
    re.compile(PATH_START + r'[A-Za-z]:\\Users\\[^\s"\'\\]+(?:\\[^\s"\'\\]+)*'),                     # Windows home
)


def local_paths_in(text):
    """The distinct machine-local absolute paths in `text`, in order of appearance."""
    found = []
    for pattern in LOCAL_PATH_PATTERNS:
        for match in pattern.finditer(text):
            if match.group(0) not in found:
                found.append(match.group(0))
    return found


def is_local_absolute_path(path):
    """True when `path` (a file name, not text) is absolute or names a machine-local folder."""
    return path.startswith(('/', '\\')) or bool(re.match(r'^[A-Za-z]:[\\/]', path)) or bool(local_paths_in(path))
