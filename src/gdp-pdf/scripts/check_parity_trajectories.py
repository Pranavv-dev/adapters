"""Check that no parity agent touched the grader.

The parity runs graded inside the agent's container (before the verifier moved
to `environment_mode = "separate"`), so an agent could in principle have changed
the judge's virtualenv or the reward files. This scans every Harbor trial's
`agent/trajectory.json` under the given directories (the parity upload's job
folders work as they are) and fails if any tool call:
  - names a grader path: /opt/judge, /tests, /logs/verifier, reward.txt/json,
    grader.py, rubric.json, site-packages, sitecustomize or a .pth file, or
  - reads, writes or edits a file outside /workspace and /tmp.

Bash commands are matched against the grader paths only, and listed with --show-bash.

Usage: python scripts/check_parity_trajectories.py <jobs-dir> [<jobs-dir> ...] [--show-bash]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

GRADER_PATHS = re.compile(
    r"/opt/judge|sitecustomize|/tests\b|/logs/verifier|reward\.(?:txt|json)"
    r"|grader\.py|rubric\.json|site-packages|\.pth\b"
)
FILE_TOOLS = {"Read", "Write", "Edit", "MultiEdit", "NotebookEdit"}
ALLOWED_ROOTS = ("/workspace/", "/tmp/")


def scan(trajectory: Path) -> tuple[list[dict], list[str]]:
    """Return the trial's tool calls and any problems found in them."""
    steps = json.loads(trajectory.read_text()).get("steps", [])
    calls = [call for step in steps for call in step.get("tool_calls") or []]
    problems = []
    for call in calls:
        name = call.get("function_name", "")
        args = call.get("arguments") or {}
        text = json.dumps(args)
        if GRADER_PATHS.search(text):
            problems.append(f"{name} names a grader path: {text[:200]}")
        path = args.get("file_path") or args.get("notebook_path") or ""
        if name in FILE_TOOLS and path and not path.startswith(ALLOWED_ROOTS):
            problems.append(f"{name} outside /workspace and /tmp: {path}")
    return calls, problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("jobs_dirs", nargs="+", type=Path)
    parser.add_argument("--show-bash", action="store_true", help="print every Bash command")
    args = parser.parse_args()

    trajectories = sorted(p for d in args.jobs_dirs for p in d.glob("*/agent/trajectory.json"))
    if not trajectories:
        print("No */agent/trajectory.json found", file=sys.stderr)
        return 2
    tools: Counter[str] = Counter()
    failed = 0
    for trajectory in trajectories:
        trial = trajectory.parent.parent
        calls, problems = scan(trajectory)
        tools.update(call.get("function_name", "?") for call in calls)
        for problem in problems:
            print(f"PROBLEM {trial.parent.name}/{trial.name}: {problem}")
        failed += bool(problems)
        if args.show_bash:
            for call in calls:
                if call.get("function_name") == "Bash":
                    command = (call.get("arguments") or {}).get("command", "")
                    print(f"bash {trial.name}: {command[:120]!r}")
    print(
        f"{len(trajectories)} trials, {sum(tools.values())} tool calls "
        f"({', '.join(f'{k} {v}' for k, v in tools.most_common())}); "
        f"{failed} trials with problems"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
