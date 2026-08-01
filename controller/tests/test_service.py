import subprocess

from controller.service import DockerController


def test_controller_reports_each_component_and_failure() -> None:
    def runner(args: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
        assert args[-3:] == ("--all", "--format", "json")
        return subprocess.CompletedProcess(
            args, 0, '{"Service":"api","State":"running","Health":"healthy"}\n'
            '{"Service":"worker","State":"exited","Health":""}\n', ""
        )

    statuses = DockerController(runner=runner).status()
    by_name = {status.name: status for status in statuses}

    assert by_name["api"].ok
    assert by_name["worker"].ok is False
    assert by_name["caddy"].state == "stopped"


def test_controller_uses_wait_for_start() -> None:
    calls: list[tuple[str, ...]] = []

    def runner(args: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    DockerController(runner=runner).start()

    assert calls == [("docker", "compose", "up", "-d", "--wait")]
