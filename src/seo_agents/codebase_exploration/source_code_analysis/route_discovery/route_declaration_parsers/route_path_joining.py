"""join_route(): a child route path joined onto its parent's (absolute child paths win); used by every parser here."""

import re


def join_route(parent, child):
    child = (child or '').strip()
    if child.startswith('/'):
        return '/' + child.strip('/') if child.strip('/') else '/'
    combined = (parent or '').rstrip('/') + '/' + child
    combined = re.sub(r'/+', '/', combined)
    return combined.rstrip('/') or '/'
