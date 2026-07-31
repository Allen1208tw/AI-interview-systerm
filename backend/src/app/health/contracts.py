from typing import Literal

from pydantic import BaseModel


class ComponentHealth(BaseModel):
    name: str
    status: Literal["ok", "error"]
    detail: str | None = None


class SystemHealth(BaseModel):
    status: Literal["ok", "degraded"]
    components: list[ComponentHealth]
