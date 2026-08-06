from app.jobs.service import _complete_assessment


def test_structured_language_and_degree_requirements_override_wrong_ai_claims() -> None:
    result = _complete_assessment(
        {
            "education_assessment": "背景良好",
            "language_assessment": "台北軟體研發中心，八年經驗",
            "education_evidence": ["背景良好"],
            "language_evidence": ["台北軟體研發中心"],
        },
        "王小明，資訊工程學士，英文 TOEIC 700",
        "學歷要求：碩士以上\n[外語能力] 英文 聽｜中等、說｜中等、讀｜中等、寫｜中等",
    )

    assert "碩士" in str(result["education_assessment"])
    assert "未達" in str(result["education_assessment"])
    assert "背景良好" not in str(result["education_assessment"])
    assert "英文 聽｜中等、說｜中等、讀｜中等、寫｜中等" in str(result["language_assessment"])
    assert "台北軟體研發中心" not in result["language_evidence"]
    assert any("職缺原文" in item for item in result["language_evidence"])
    assert any("履歷原文" in item for item in result["language_evidence"])


def test_language_assessment_is_explicit_when_job_and_resume_have_no_language_data() -> None:
    result = _complete_assessment(
        {"language_assessment": "", "language_evidence": []},
        "資訊工程學士，熟悉 Python",
        "[職缺來源快照]\n負責 Linux 系統維運",
    )

    assert result["language_assessment"] == (
        "職缺未列明外語能力要求；履歷也未提供可辨識的外語能力，"
        "因此本次無法進行外語程度比對。"
    )
    assert result["language_evidence"] == []


def test_english_resume_language_is_assessed_without_a_job_language_requirement() -> None:
    result = _complete_assessment(
        {"language_assessment": "unrelated AI text", "language_evidence": []},
        "Education: Bachelor. English: Fluent. TOEIC 850.",
        "[職缺來源快照]\nMaintain Linux services.",
    )

    assert "職缺未列明外語能力要求" in str(result["language_assessment"])
    assert "English" in str(result["language_assessment"])
    assert "TOEIC" in str(result["language_assessment"])
    assert any("履歷原文" in item for item in result["language_evidence"])
