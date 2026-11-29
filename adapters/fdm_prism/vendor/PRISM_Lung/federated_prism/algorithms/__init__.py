from .custom import CustomPRISM
from .github import GitHubPRISM

def make_backend(name, parameters=None):
    factories = {"custom": CustomPRISM, "github": GitHubPRISM}
    if name not in factories:
        raise ValueError(f"Unknown backend: {name}")
    return factories[name](**(parameters or {}))
