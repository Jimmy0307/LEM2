"""Reserved backend until the recovered adapter has its pinned runtime and parity checks."""
class GitHubBackendUnavailable(RuntimeError):
    pass

class GitHubPRISM:
    name = "github"
    supports_common_rules = None  # Cannot verify without original adapter.

    def __init__(self, **parameters):
        raise GitHubBackendUnavailable(
            "The original adapter is archived under sources/original/project, but its pinned upstream runtime is not distributed. "
            "See docs/source-recovery.md and docs/NOTICE.md; restore the runtime and verify parity before "
            "enabling this backend. No custom fallback is permitted.")

