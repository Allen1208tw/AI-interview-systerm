from dataclasses import asdict, dataclass
from typing import Protocol


@dataclass(frozen=True)
class JobListing:
    source: str
    external_id: str
    title: str
    company: str
    location: str
    summary: str
    url: str

    def serialise(self) -> dict[str, str]:
        return asdict(self)


class JobSearchProvider(Protocol):
    def search(self, keyword: str) -> list[JobListing]: ...


class EmptyJobSearchProvider:
    def search(self, keyword: str) -> list[JobListing]:
        return []
