from app.jobs.openai import _normalise


def test_openai_analysis_preserves_critical_threshold_status() -> None:
    result = _normalise({"score": 80, "critical_threshold_met": True})

    assert result["critical_threshold_met"] is True


def test_openai_analysis_defaults_missing_critical_threshold_to_false() -> None:
    result = _normalise({"score": 80})

    assert result["critical_threshold_met"] is False
