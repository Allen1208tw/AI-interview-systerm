from app.github.client import (
    GitHubAppApiClient,
    GitHubAppClient,
    UnconfiguredGitHubAppClient,
)
from app.settings import Settings


def github_client_from_settings(settings: Settings) -> GitHubAppClient:
    if (
        settings.github_app_id is None
        or not settings.github_app_slug
        or not settings.github_app_private_key
    ):
        return UnconfiguredGitHubAppClient()
    return GitHubAppApiClient(
        settings.github_app_id,
        settings.github_app_slug,
        settings.github_app_private_key,
    )
