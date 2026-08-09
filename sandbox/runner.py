from __future__ import annotations

import sys


def main() -> None:
    source = sys.stdin.read()
    namespace: dict[str, object] = {"__name__": "__main__"}
    exec(compile(source, "submission.py", "exec"), namespace, namespace)


if __name__ == "__main__":
    main()
