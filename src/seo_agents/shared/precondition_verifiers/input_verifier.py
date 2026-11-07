"""Input checks: container entrypoint arguments, the analysis bundle handed to `publish`, the seo_reports folder
given to the stage CLIs, repository-relative paths."""

from seo_agents.shared.errors.exceptions import InvalidInputError, PreconditionError
from seo_agents.shared.precondition_verifiers.github_verifier import is_valid_github_url

CONTAINER_USAGE = "usage: container_phase_entrypoint.py [analyze|publish] <github_url> [site_url|bundle]"


class InputVerifier:
    """Checks on values handed to the sandbox from outside (command line, bundle file, extra file paths)."""

    def verify_container_request(self, request):
        """`request` has .phase ('analyze' | 'publish' | 'all'), .github_url and .argument (site URL or bundle path);
        a missing value is None. Checked before the phase starts."""
        if request.github_url is None:
            raise InvalidInputError(CONTAINER_USAGE)
        if not is_valid_github_url(request.github_url):
            raise InvalidInputError("Refusing malformed GitHub URL: " + repr(request.github_url))

    def verify_bundle_argument(self, request):
        """The publish phase needs the bundle path `analyze` printed (checked once the phase has started)."""
        if request.argument is None:
            raise InvalidInputError("publish needs the bundle path printed by analyze")

    def verify_bundle(self, bundle, github_url):
        """The bundle written by `analyze` must belong to the repository being published."""
        if bundle.get("github_url") != github_url:
            raise InvalidInputError("Bundle was produced for a different repository")

    def verify_site_model_dir(self, model_dir, root):
        """A reports folder handed to keyword research / on-page must hold a site model (index.json).
        FileNotFoundError, as before, so callers that catch it keep working."""
        if not (model_dir / 'index.json').exists():
            raise FileNotFoundError('No site model index.json under ' + str(root))

    def verify_choice(self, value, choices, message, error=InvalidInputError):
        """Raise `error(message)` unless `value` is one of `choices`."""
        if value not in choices:
            raise error(message)

    def verify_source_captured(self, snapshot):
        """An LLM extractor needs at least one captured text file from the repository snapshot."""
        if not snapshot['files']:
            raise ValueError('No captured textual source; inspect inventory before generating an extractor')

    def verify_reports(self, reports, categories, *, require_any=True):
        """Shape of the in-memory reports handed to the PR publisher: a dict of known categories, and at least one
        report unless extra files are committed. (Each report's contract is checked by codebase_exploration.)"""
        if not isinstance(reports, dict):
            raise InvalidInputError("PR publication requires an in-memory reports dictionary")
        unknown = sorted(set(reports) - set(categories))
        if unknown:
            raise InvalidInputError("Unknown report categories: " + str(unknown))
        if require_any and not reports:
            raise PreconditionError("Nothing to publish: no reports and no extra files")

    def verify_relative_path(self, relative):
        """`relative` when it stays inside the repository (not absolute, no '..', no NUL)."""
        if not relative or relative.startswith("/") or ".." in relative.split("/") or "\0" in relative:
            raise InvalidInputError("extra file path must stay inside the repository: " + repr(relative))
        return relative
