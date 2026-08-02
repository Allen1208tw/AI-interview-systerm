from app.auth.service import AuthError, AuthService
from .models import SelectedJob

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

    def select(self, token: str | None, listing: JobListing) -> dict[str, object]:
        try:
            user = self.auth.authenticate(token)
        except AuthError as error:
            raise JobSearchError(error.status_code, error.detail) from error
        now = self.auth.now()
        with self.auth.sessions.begin() as db:
            selected = SelectedJob(
                user_id=user.id,
                source=listing.source,
                external_id=listing.external_id,
                title=listing.title,
                company=listing.company,
                location=listing.location,
                summary=listing.summary,
                url=listing.url,
                selected_at=now,
            )
            db.add(selected)
            db.flush()
            return {"id": selected.id, **listing.serialise()}
