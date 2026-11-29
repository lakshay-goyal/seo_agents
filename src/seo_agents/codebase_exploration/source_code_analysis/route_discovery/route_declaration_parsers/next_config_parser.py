"""next_config(): the literal basePath and i18n locales declared in next.config.* (applied to Next routes later)."""

import re


def next_config(index):
    """basePath and i18n locales declared in next.config.* (literal values only)."""
    for path in index.paths():
        if re.search(r'(?:^|/)next\.config\.[cm]?[jt]s$', path):
            text = index.files[path]
            base = re.search(r'''\bbasePath\s*:\s*['"`]([^'"`]*)['"`]''', text)
            locales = re.search(r'''\blocales\s*:\s*\[([^\]]*)\]''', text)
            default = re.search(r'''\bdefaultLocale\s*:\s*['"`]([^'"`]+)['"`]''', text)
            return {'file': path, 'base_path': base.group(1).rstrip('/') if base else '',
                    'locales': re.findall(r'''['"`]([^'"`]+)['"`]''', locales.group(1)) if locales else [],
                    'default_locale': default.group(1) if default else None}
    return None
