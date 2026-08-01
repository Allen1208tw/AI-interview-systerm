from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from typing import Callable, Sequence


@dataclass(frozen=True)
class ComponentStatus:
    name: str
    state: str
    health: str

    @property
    def ok(self) -> bool:
        return self.state == "running" and self.health in {"", "healthy"}


class ControllerError(RuntimeError):
    """A user-actionable Docker controller failure."""


Runner = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]


class DockerController:
    expected_services = frozenset({"caddy", "web", "api", "worker", "mysql", "redis"})

    def __init__(self, project_dir: str = ".", runner: Runner | None = None) -> None:
        self.project_dir = project_dir
        self._runner = runner or self._run

    def start(self) -> None:
        self._execute(("docker", "compose", "up", "-d", "--wait"))

    def stop(self) -> None:
        self._execute(("docker", "compose", "down", "--timeout", "30"))

    def status(self) -> list[ComponentStatus]:
        result = self._execute(("docker", "compose", "ps", "--all", "--format", "json"))
        rows = [line for line in result.stdout.splitlines() if line.strip()]
        statuses: list[ComponentStatus] = []
        for row in rows:
            try:
                payload = json.loads(row)
            except json.JSONDecodeError as exc:
                raise ControllerError("Docker 回傳的服務狀態格式無法解析。") from exc
            statuses.append(
                ComponentStatus(
                    name=str(payload.get("Service", payload.get("Name", "unknown"))),
                    state=str(payload.get("State", "unknown")).lower(),
                    health=str(payload.get("Health", "")).lower(),
                )
            )
        found = {status.name for status in statuses}
        statuses.extend(
            ComponentStatus(name=name, state="stopped", health="")
            for name in sorted(self.expected_services - found)
        )
        return statuses

    def _execute(self, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        result = self._runner(args)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise ControllerError(detail or "Docker 指令執行失敗。")
        return result

    def _run(self, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            list(args),
            cwd=self.project_dir,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
