import pytest

from controller.packages import ApprovedPackagePolicy, PackagePolicyError


def test_policy_resolves_only_exactly_pinned_approved_packages() -> None:
    policy = ApprovedPackagePolicy()

    result = policy.resolve(("numpy==2.1.3", "pandas==2.2.3", "numpy==2.1.3"))

    assert result.requirements == ("numpy==2.1.3", "pandas==2.2.3")
    assert result.index_url == "https://pypi.org/simple"


@pytest.mark.parametrize(
    "requirements",
    [
        ("numpy",),
        ("numpy==2.2.0",),
        ("pytorch==2.4.0",),
        ("tensorflow==2.18.0",),
        ("https://example.com/package.whl",),
    ],
)
def test_policy_rejects_unpinned_deep_learning_or_unapproved_packages(
    requirements: tuple[str, ...],
) -> None:
    policy = ApprovedPackagePolicy()

    with pytest.raises(PackagePolicyError, match="not approved"):
        policy.resolve(requirements)


def test_policy_rejects_nonapproved_package_source() -> None:
    policy = ApprovedPackagePolicy()

    with pytest.raises(PackagePolicyError, match="approved source"):
        policy.resolve(("scipy==1.14.1",), index_url="https://mirror.invalid/simple")


def test_policy_records_approved_installation_plan(caplog: pytest.LogCaptureFixture) -> None:
    policy = ApprovedPackagePolicy()
    caplog.set_level("INFO")

    policy.resolve(("scikit-learn==1.5.2",))

    assert "approved_package_installation" in caplog.text
    assert "scikit-learn==1.5.2" in caplog.text
