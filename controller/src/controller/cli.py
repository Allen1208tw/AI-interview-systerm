from __future__ import annotations

import argparse

from controller.service import ControllerError, DockerController


def main() -> int:
    parser = argparse.ArgumentParser(description="AI 面試系統 Windows 控制器")
    parser.add_argument("command", choices=("start", "stop", "status"))
    parser.add_argument("--project-dir", default=".")
    args = parser.parse_args()
    controller = DockerController(args.project_dir)
    try:
        if args.command == "start":
            controller.start()
            print("系統已啟動。")
        elif args.command == "stop":
            controller.stop()
            print("系統已停止。")
        else:
            statuses = controller.status()
            for component in statuses:
                state = "正常" if component.ok else "異常"
                print(f"{component.name}: {state} ({component.state}/{component.health or 'none'})")
            return 0 if statuses and all(component.ok for component in statuses) else 1
    except ControllerError as exc:
        print(f"操作失敗：{exc}")
        return 1
    return 0
