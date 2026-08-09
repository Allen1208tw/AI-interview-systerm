from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Final

APPROVED_INDEX_URL: Final = "https://pypi.org/simple"
APPROVED_REQUIREMENTS: Final = frozenset(
    {
        "numpy==2.1.3",
        "pandas==2.2.3",
        "scipy==1.14.1",
        "scikit-learn==1.5.2",
    }
)
logger = logging.getLogger(__name__)


class PackagePolicyError(ValueError):
    """Raised when a requested package cannot be safely installed."""


@dataclass(frozen=True)
class PackageInstallationPlan:
    """The immutable, auditable inputs that a controlled installer may use."""

    requirements: tuple[str, ...]
    index_url: str


class ApprovedPackagePolicy:
    """Allow only reviewed, reproducible Python data-tool dependencies.

    The execution container has no network access.  This policy is the sole
    seam for any future controlled installation queue before it prepares an
    isolated image; user supplied index URLs, version ranges, and direct URLs
    are deliberately not accepted.
    """

    def resolve(
        self,
        requirements: tuple[str, ...],
        *,
        index_url: str = APPROVED_INDEX_URL,
    ) -> PackageInstallationPlan:
        if index_url != APPROVED_INDEX_URL:
            raise PackagePolicyError("Package source is not an approved source.")

        unique_requirements = tuple(dict.fromkeys(requirements))
        unapproved = set(unique_requirements) - APPROVED_REQUIREMENTS
        if unapproved:
            raise PackagePolicyError("One or more requested packages are not approved.")

        plan = PackageInstallationPlan(
            requirements=unique_requirements,
            index_url=APPROVED_INDEX_URL,
        )
        logger.info(
            "approved_package_installation requirements=%s index_url=%s",
            plan.requirements,
            plan.index_url,
        )
        return plan
