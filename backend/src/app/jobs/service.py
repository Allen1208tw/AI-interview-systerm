from app.auth.service import AuthError, AuthService

from .provider import JobListing, JobSearchProvider


class JobSearchError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


class JobSearchService:
    def __init__(self, auth: AuthService, provider: JobSearchProvider) -> None:
        self.auth = auth
        self.provider = provider

    def search(self, token: str | None, keyword: str) -> list[JobListing]:
        try:
            self.auth.authenticate(token)
        except AuthError as error:
            raise JobSearchError(error.status_code, error.detail) from error
        cleaned = keyword.strip()
        if not cleaned:
            raise JobSearchError(422, "請輸入職缺關鍵字")
        try:
            return self.provider.search(cleaned)
        except Exception as error:
            raise JobSearchError(503, "職缺來源暫時無法使用") from error
