from __future__ import annotations

import json
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from io import BufferedReader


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


class SandboxCapacityError(RuntimeError):
    """Raised instead of allowing concurrent submissions to exhaust the host."""


Runner = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]
SandboxRunner = Callable[[Sequence[str], str], subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class ExecutionLimits:
    """Hard limits applied to every untrusted Python execution."""

    question_duration_seconds = 5 * 60
    warning_at_seconds = 60
    execution_timeout_seconds = 180
    cpus = "2"
    memory = "2g"
    tmpfs = "1g"
    output_bytes = 10 * 1024 * 1024
    processes = "64"

    @classmethod
    def as_api_payload(cls) -> dict[str, int]:
        return {
            "question_duration_seconds": cls.question_duration_seconds,
            "warning_at_seconds": cls.warning_at_seconds,
            "execution_timeout_seconds": cls.execution_timeout_seconds,
            "cpu_cores": int(cls.cpus),
            "memory_bytes": 2 * 1024 * 1024 * 1024,
            "tmpfs_bytes": 1024 * 1024 * 1024,
            "output_bytes": cls.output_bytes,
            "process_limit": int(cls.processes),
        }


class OutputLimitExceeded(RuntimeError):
    """Raised after the controller stops a process that floods its output pipes."""

    def __init__(self, stdout: str, stderr: str) -> None:
        self.stdout = stdout
        self.stderr = stderr
        super().__init__("Sandbox output exceeded its limit")


class DockerSandbox:
    """The only component permitted to turn untrusted source into a Docker process."""

    image = "ai-interview-python-sandbox:local"

    def __init__(
        self, runner: SandboxRunner | None = None, max_concurrent: int = 4
    ) -> None:
        self._runner = runner or self._run
        self._capacity = threading.BoundedSemaphore(max_concurrent)

    def execute(self, source: str) -> dict[str, str]:
        if not self._capacity.acquire(blocking=False):
            raise SandboxCapacityError("The sandbox is at capacity")
        try:
            return self._execute_bounded(source)
        finally:
            self._capacity.release()

    def _execute_bounded(self, source: str) -> dict[str, str]:
        args = (
            "docker", "run", "--rm", "-i", "--pull", "never",
            "--network", "none", "--read-only", "--ipc", "none",
            "--tmpfs", f"/tmp:rw,nosuid,nodev,size={ExecutionLimits.tmpfs}",
            "--user", "10001:10001", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--pids-limit", ExecutionLimits.processes,
            "--cpus", ExecutionLimits.cpus, "--memory", ExecutionLimits.memory,
            "--memory-swap", ExecutionLimits.memory,
            "--ulimit", "nofile=128:128",
            "--ulimit", f"fsize={ExecutionLimits.output_bytes}:{ExecutionLimits.output_bytes}",
            self.image,
        )
        try:
            result = self._runner(args, source)
        except OutputLimitExceeded as error:
            return {
                "status": "output_limit",
                "stdout": error.stdout,
                "stderr": error.stderr,
                "reason": "輸出超過 10 MB，已安全截斷；這次不會自動扣分。",
            }
        except subprocess.TimeoutExpired as error:
            return {
                "status": "time_limit",
                "stdout": _as_text(error.output),
                "stderr": _as_text(error.stderr),
                "reason": "單次執行超過 180 秒，已安全停止；這次不會自動扣分。",
            }
        stdout, stderr, output_limited = _limit_output(result.stdout, result.stderr)
        if output_limited:
            return {
                "status": "output_limit",
                "stdout": stdout,
                "stderr": stderr,
                "reason": "輸出超過 10 MB，已安全截斷；這次不會自動扣分。",
            }
        if result.returncode in {137, 139}:
            return {
                "status": "resource_limit",
                "stdout": stdout,
                "stderr": stderr,
                "reason": "程式超過記憶體或程序資源限制，已安全停止；這次不會自動扣分。",
            }
        status = "completed" if result.returncode == 0 else "exception"
        if "SyntaxError" in stderr:
            status = "syntax_error"
        return {"status": status, "stdout": stdout, "stderr": stderr}

    @staticmethod
    def _run(args: Sequence[str], source: str) -> subprocess.CompletedProcess[str]:
        process = subprocess.Popen(
            list(args),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert process.stdin is not None
        assert process.stdout is not None
        assert process.stderr is not None
        output = _BoundedOutput(ExecutionLimits.output_bytes)
        readers = (
            threading.Thread(
                target=_read_stream,
                args=(process.stdout, output.add_stdout),
                daemon=True,
            ),
            threading.Thread(
                target=_read_stream,
                args=(process.stderr, output.add_stderr),
                daemon=True,
            ),
        )
        for reader in readers:
            reader.start()
        try:
            process.stdin.write(source.encode("utf-8"))
            process.stdin.close()
            deadline = time.monotonic() + ExecutionLimits.execution_timeout_seconds
            while process.poll() is None:
                if output.exceeded:
                    process.kill()
                    process.wait()
                    raise OutputLimitExceeded(output.stdout(), output.stderr())
                if time.monotonic() >= deadline:
                    process.kill()
                    process.wait()
                    raise subprocess.TimeoutExpired(
                        list(args), ExecutionLimits.execution_timeout_seconds
                    )
                time.sleep(0.01)
            for reader in readers:
                reader.join()
            if output.exceeded:
                raise OutputLimitExceeded(output.stdout(), output.stderr())
            return subprocess.CompletedProcess(
                args=list(args),
                returncode=process.returncode,
                stdout=output.stdout(),
                stderr=output.stderr(),
            )
        finally:
            for reader in readers:
                reader.join(timeout=1)


class _BoundedOutput:
    """Thread-safe, combined 10MB capture shared by stdout and stderr readers."""

    def __init__(self, maximum_bytes: int) -> None:
        self._maximum_bytes = maximum_bytes
        self._stdout = bytearray()
        self._stderr = bytearray()
        self._total_bytes = 0
        self._exceeded = False
        self._lock = threading.Lock()

    @property
    def exceeded(self) -> bool:
        with self._lock:
            return self._exceeded

    def add_stdout(self, chunk: bytes) -> None:
        self._add(self._stdout, chunk)

    def add_stderr(self, chunk: bytes) -> None:
        self._add(self._stderr, chunk)

    def _add(self, destination: bytearray, chunk: bytes) -> None:
        with self._lock:
            remaining = self._maximum_bytes - self._total_bytes
            if remaining <= 0:
                self._exceeded = True
                return
            accepted = chunk[:remaining]
            destination.extend(accepted)
            self._total_bytes += len(accepted)
            if len(accepted) < len(chunk):
                self._exceeded = True

    def stdout(self) -> str:
        with self._lock:
            return bytes(self._stdout).decode("utf-8", errors="replace")

    def stderr(self) -> str:
        with self._lock:
            return bytes(self._stderr).decode("utf-8", errors="replace")


def _read_stream(stream: BufferedReader, append: Callable[[bytes], None]) -> None:
    while chunk := stream.read(64 * 1024):
        append(chunk)


def _as_text(value: str | bytes | None) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value or ""


def _limit_output(stdout: str, stderr: str) -> tuple[str, str, bool]:
    """Keep controller memory bounded and preserve stderr before truncating stdout."""
    stderr_bytes = stderr.encode("utf-8", errors="replace")
    stdout_bytes = stdout.encode("utf-8", errors="replace")
    total = len(stderr_bytes) + len(stdout_bytes)
    if total <= ExecutionLimits.output_bytes:
        return stdout, stderr, False
    stderr = stderr_bytes[: ExecutionLimits.output_bytes].decode("utf-8", errors="ignore")
    remaining = max(ExecutionLimits.output_bytes - len(stderr.encode("utf-8")), 0)
    stdout = stdout_bytes[:remaining].decode("utf-8", errors="ignore")
    return stdout, stderr, True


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
