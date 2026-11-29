"""path_for_report(): how a file location is written INSIDE a report, so no report holds a machine-local path.

Reports are committed to the client's repository (the reports pull request, `seo_optimization --publish`). A value
such as '/Users/alice/work/site/seo_reports/site_model' would tell every reader of that repository how one
developer's machine is laid out, and it means nothing on any other machine. So a report names a location relative
to the folder that holds seo_reports/ (the repository checkout):

    path_for_report('/Users/alice/work/site/seo_reports/site_model', '/Users/alice/work/site')
        -> 'seo_reports/site_model'
    path_for_report('/Users/alice/private/ledger.json', '/Users/alice/work/site')
        -> '<outside the repository>/ledger.json'        (only the file name is kept)
    path_for_report(None, anything) -> None

The in-memory state of a run keeps the real paths; only the value written into a report goes through this function.
"""

from pathlib import Path

OUTSIDE_THE_REPOSITORY = '<outside the repository>'


def path_for_report(path, repository_dir):
    """`path` relative to `repository_dir` in POSIX form ('.' for the folder itself); a path outside it becomes
    '<outside the repository>/<file name>'; None or '' stays None."""
    if not path:
        return None
    # Compared as given and with symbolic links resolved: /tmp is a link to /private/tmp on macOS, and the two
    # arguments do not always arrive in the same form.
    for location, base in ((Path(path).absolute(), Path(repository_dir).absolute()),
                           (Path(path).resolve(), Path(repository_dir).resolve())):
        if location.is_relative_to(base):
            return location.relative_to(base).as_posix()
    return OUTSIDE_THE_REPOSITORY + '/' + Path(path).name
