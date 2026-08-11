"""Runtime adapters for the server-managed OpenAI key.

AI domains receive only a callable that returns the decrypted key. They never
read environment variables, database records, or encryption details themselves.
"""

from collections.abc import Callable

from app.auth.shared_openai_key import SharedOpenAIKeyUnavailable
from app.interviews.openai import OpenAIInterviewQuestionGenerator
from app.jobs.openai import OpenAIAnalysisError, OpenAIResumeAnalyzer
from app.matches.openai import OpenAIJobPreflightExtractor, OpenAIPreflightError
from app.matches.preflight import Extractor

type OpenAIKeyFactory = Callable[[], str]
type JobAnalyzer = Callable[[str, str], dict[str, object]]
type InterviewQuestionGenerator = Callable[[dict[str, object]], str]


def shared_key_job_analyzer(key_factory: OpenAIKeyFactory, model: str) -> JobAnalyzer:
    """Return an analyzer which fails closed when no usable shared key exists."""

    def analyze(resume: str, job: str) -> dict[str, object]:
        try:
            api_key = key_factory()
        except SharedOpenAIKeyUnavailable as error:
            raise OpenAIAnalysisError("共用 OpenAI Key 尚未設定或目前無法使用") from error
        return OpenAIResumeAnalyzer(api_key, model)(resume, job)

    return analyze


def shared_key_preflight_extractor(
    key_factory: OpenAIKeyFactory, model: str
) -> Extractor:
    """Return a preflight extractor which never falls back to an environment key."""

    def extract(request: dict[str, object]) -> object:
        try:
            api_key = key_factory()
        except SharedOpenAIKeyUnavailable as error:
            raise OpenAIPreflightError("共用 OpenAI Key 尚未設定或目前無法使用") from error
        return OpenAIJobPreflightExtractor.from_api_key(api_key, model)(request)

    return extract


def shared_key_interview_question_generator(
    key_factory: OpenAIKeyFactory, model: str
) -> InterviewQuestionGenerator:
    """Return an interview generator which obtains the key for each new question."""

    def generate(request: dict[str, object]) -> str:
        try:
            api_key = key_factory()
        except SharedOpenAIKeyUnavailable as error:
            raise RuntimeError("共用 OpenAI Key 尚未設定或目前無法使用") from error
        return OpenAIInterviewQuestionGenerator.from_api_key(api_key, model)(request)

    return generate
