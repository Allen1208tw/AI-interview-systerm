import json
import os
from collections.abc import Mapping
from typing import cast
from urllib.request import Request, urlopen


class OpenAIAnalysisError(Exception):
    pass


class OpenAIResumeAnalyzer:
    def __init__(self, api_key: str, model: str = "gpt-4.1-mini") -> None:
        self.api_key = api_key
        self.model = model

    @classmethod
    def from_env(cls) -> "OpenAIResumeAnalyzer | None":
        key = os.getenv("OPENAI_API_KEY", "").strip() or _read_dotenv("OPENAI_API_KEY")
        model = os.getenv("OPENAI_MODEL", "").strip() or _read_dotenv("OPENAI_MODEL")
        return cls(key, model or "gpt-4.1-mini") if key else None

    def __call__(self, resume: str, job: str) -> dict[str, object]:
        prompt = f"""請分析以下履歷與職缺的匹配度，只能根據提供的內容回答。
輸出單一 JSON 物件，不要 Markdown：
{{"score": 0-100, "matched_terms": ["符合技能"], "missing_terms": ["缺少技能"],
"resume_skills": ["履歷技能"], "required_skills": ["職缺要求技能"],
"explanation": "繁體中文詳細說明", "improvement_suggestions": ["具體可執行建議"],
"education_assessment": "學歷背景與職缺要求的評估", "language_assessment": "外語能力評估"}}
同時提供 education_evidence、language_evidence、job_requirement_evidence 三個陣列，
每項放入從履歷或職缺原文找到的短句；找不到時必須回傳空陣列，不可捏造。
職缺中的「外語能力」是明確要求：必須在 language_assessment 對照職缺要求的語言與聽、說、讀、寫程度，
再對照履歷中可驗證的外語能力、檢定或使用經驗；任一邊沒有資料都要清楚說明。
職缺中的「電腦專長」是 required_skills 與 job_requirement_evidence 的來源；
例如 LINUX 必須列為職缺要求技能。
若職缺原文含有 [電腦專長]，必須列出其中每一項技能，不能只挑第一項或熟悉的項目；
例如 LINUX、Shell Script、Python 都必須保留在 required_skills 或 job_requirement_evidence。
職缺標題、地點、年資與產業描述不得當作外語能力證據；只能引用 [外語能力] 或履歷原文。
若職缺明示碩士或博士門檻，教育評估必須比較履歷最高學位，不可只使用「背景良好」等籠統結論。

履歷：
{resume[:20000]}

職缺：
{job[:20000]}"""
        body = json.dumps(
            {
                "model": self.model,
                "input": prompt,
                "store": False,
                "temperature": 0.1,
            }
        ).encode()
        request = Request(
            "https://api.openai.com/v1/responses",
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=45) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception as error:
            raise OpenAIAnalysisError("OpenAI 分析服務目前無法使用") from error
        text = _output_text(payload)
        try:
            result = json.loads(text)
        except json.JSONDecodeError as error:
            raise OpenAIAnalysisError("OpenAI 回傳格式無法解析") from error
        return _normalise(result)


def unavailable_analyzer(resume: str, job: str) -> dict[str, object]:
    del resume, job
    raise OpenAIAnalysisError("尚未設定 OPENAI_API_KEY，無法進行 AI 匹配分析")


def _read_dotenv(name: str) -> str:
    try:
        with open(".env", encoding="utf-8") as dotenv:
            for line in dotenv:
                if line.startswith(f"{name}="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        return ""
    return ""


def _output_text(payload: Mapping[str, object]) -> str:
    if isinstance(payload.get("output_text"), str):
        return cast(str, payload["output_text"])
    output = payload.get("output", [])
    if isinstance(output, list):
        for item in output:
            if isinstance(item, Mapping):
                content = item.get("content", [])
                if isinstance(content, list):
                    for part in content:
                        if isinstance(part, Mapping) and isinstance(part.get("text"), str):
                            return cast(str, part["text"])
    raise OpenAIAnalysisError("OpenAI 沒有回傳分析內容")


def _normalise(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise OpenAIAnalysisError("OpenAI 回傳的分析不是 JSON 物件")
    return {
        "score": _safe_score(value.get("score", 0)),
        "matched_terms": [str(item) for item in value.get("matched_terms", [])],
        "missing_terms": [str(item) for item in value.get("missing_terms", [])],
        "resume_skills": [str(item) for item in value.get("resume_skills", [])],
        "required_skills": [str(item) for item in value.get("required_skills", [])],
        "explanation": str(value.get("explanation", "")),
        "improvement_suggestions": [str(item) for item in value.get("improvement_suggestions", [])],
        "education_assessment": str(value.get("education_assessment", "未提供足夠學歷資訊")),
        "language_assessment": str(value.get("language_assessment", "未提供足夠外語資訊")),
        "education_evidence": [str(item) for item in value.get("education_evidence", [])],
        "language_evidence": [str(item) for item in value.get("language_evidence", [])],
        "job_requirement_evidence": [
            str(item) for item in value.get("job_requirement_evidence", [])
        ],
    }


def _safe_score(value: object) -> int:
    try:
        return max(0, min(100, int(float(str(value)))))
    except (TypeError, ValueError):
        raise OpenAIAnalysisError("OpenAI 回傳的匹配度格式無法解析") from None
