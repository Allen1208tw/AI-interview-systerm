import subprocess
import sys
import threading

import pytest
from controller.service import (
    DockerSandbox,
    ExecutionLimits,
    OutputLimitExceeded,
    SandboxCapacityError,
    _BoundedOutput,
)


def test_sandbox_runs_each_submission_in_a_restricted_ephemeral_container() -> None:
    calls: list[tuple[tuple[str, ...], str]] = []

    def runner(args: tuple[str, ...], source: str) -> subprocess.CompletedProcess[str]:
        calls.append((args, source))
        return subprocess.CompletedProcess(args, 0, "hello from sandbox\n", "")

    result = DockerSandbox(runner=runner).execute("print('hello from sandbox')")

    args, source = calls[0]
    assert source == "print('hello from sandbox')"
    assert result == {"status": "completed", "stdout": "hello from sandbox\n", "stderr": ""}
    assert args[:4] == ("docker", "run", "--rm", "-i")
    assert "--network" in args and args[args.index("--network") + 1] == "none"
    assert "--read-only" in args
    assert "--user" in args and args[args.index("--user") + 1] == "10001:10001"
    assert "--cap-drop" in args and args[args.index("--cap-drop") + 1] == "ALL"
    assert (
        "--security-opt" in args
        and args[args.index("--security-opt") + 1] == "no-new-privileges"
    )
    assert "--cpus" in args and args[args.index("--cpus") + 1] == "2"
    assert "--memory" in args and args[args.index("--memory") + 1] == "2g"
    assert "--memory-swap" in args and args[args.index("--memory-swap") + 1] == "2g"
    assert "--pids-limit" in args and args[args.index("--pids-limit") + 1] == "64"
    assert "fsize=10485760:10485760" in args
    assert "nofile=128:128" in args
    assert "--pull" in args and args[args.index("--pull") + 1] == "never"
    assert "--ipc" in args and args[args.index("--ipc") + 1] == "none"
    assert "size=1g" in args[args.index("--tmpfs") + 1]
    assert "-v" not in args and "--volume" not in args


def test_sandbox_classifies_syntax_errors_without_hiding_stderr() -> None:
    def runner(args: tuple[str, ...], source: str) -> subprocess.CompletedProcess[str]:
        del source
        return subprocess.CompletedProcess(args, 1, "", "SyntaxError: invalid syntax\n")

    result = DockerSandbox(runner=runner).execute("if")

    assert result == {
        "status": "syntax_error",
        "stdout": "",
        "stderr": "SyntaxError: invalid syntax\n",
    }


def test_sandbox_reports_timeout_without_penalising_the_submission() -> None:
    def runner(args: tuple[str, ...], source: str) -> subprocess.CompletedProcess[str]:
        del args, source
        raise subprocess.TimeoutExpired("docker", ExecutionLimits.execution_timeout_seconds)

    result = DockerSandbox(runner=runner).execute("while True: pass")

    assert result["status"] == "time_limit"
    assert result["reason"] == "單次執行超過 180 秒，已安全停止；這次不會自動扣分。"


def test_sandbox_caps_excessive_output_with_an_actionable_reason() -> None:
    def runner(args: tuple[str, ...], source: str) -> subprocess.CompletedProcess[str]:
        del args, source
        return subprocess.CompletedProcess(
            args=(), returncode=0, stdout="x" * 11_000_000, stderr=""
        )

    result = DockerSandbox(runner=runner).execute("print('x')")

    assert result["status"] == "output_limit"
    assert len(result["stdout"].encode()) <= ExecutionLimits.output_bytes
    assert result["reason"] == "輸出超過 10 MB，已安全截斷；這次不會自動扣分。"


def test_sandbox_reports_memory_or_process_termination_without_penalising() -> None:
    def runner(args: tuple[str, ...], source: str) -> subprocess.CompletedProcess[str]:
        del source
        return subprocess.CompletedProcess(args=args, returncode=137, stdout="", stderr="")

    result = DockerSandbox(runner=runner).execute("items = [0] * 10**10")

    assert result == {
        "status": "resource_limit",
        "stdout": "",
        "stderr": "",
        "reason": "程式超過記憶體或程序資源限制，已安全停止；這次不會自動扣分。",
    }


def test_bounded_output_never_keeps_more_than_the_combined_limit() -> None:
    output = _BoundedOutput(maximum_bytes=10)

    output.add_stdout(b"12345678")
    output.add_stderr(b"abcdefgh")

    assert output.exceeded
    assert output.stdout() == "12345678"
    assert output.stderr() == "ab"


def test_runner_streams_output_and_stops_at_the_combined_limit() -> None:
    with pytest.raises(OutputLimitExceeded) as raised:
        DockerSandbox._run(
            (sys.executable, "-c", "import sys; sys.stdout.write('x' * 11000000)"), ""
        )

    assert len((raised.value.stdout + raised.value.stderr).encode()) <= ExecutionLimits.output_bytes


def test_sandbox_rejects_work_above_its_concurrency_capacity() -> None:
    entered = threading.Event()
    release = threading.Event()

    def runner(args: tuple[str, ...], source: str) -> subprocess.CompletedProcess[str]:
        del source
        entered.set()
        release.wait(timeout=2)
        return subprocess.CompletedProcess(args, 0, "", "")

    sandbox = DockerSandbox(runner=runner, max_concurrent=1)
    thread = threading.Thread(target=sandbox.execute, args=("pass",))
    thread.start()
    assert entered.wait(timeout=1)
    with pytest.raises(SandboxCapacityError):
        sandbox.execute("pass")
    release.set()
    thread.join(timeout=2)
