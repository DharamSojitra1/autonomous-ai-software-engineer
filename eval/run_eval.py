"""Run the investigation agent on the seeded-bug dataset with the configured LLM.

Usage (from the repository root, with GROQ_API_KEY set in backend/.env):

    backend/.venv/Scripts/python.exe eval/run_eval.py
    backend/.venv/Scripts/python.exe eval/run_eval.py --task T05-user_auth --pause 20

This calls the real LLM provider (sending the small, project-authored eval
repositories to it) and uses API quota. Results are saved to eval/results/.
"""

import argparse
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)  # so backend/.env is picked up

from app.agent.llm import create_chat_model
from app.evaluation.dataset import load_tasks
from app.evaluation.harness import run_eval, save_results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--task", action="append", help="Task id to run (repeatable).")
    parser.add_argument("--limit", type=int, help="Run only the first N tasks.")
    parser.add_argument("--pause", type=float, default=0.0, help="Seconds between tasks.")
    parser.add_argument(
        "--mode",
        choices=["investigate", "fix"],
        default="investigate",
        help="'fix' also asks for a patch and checks it against the task's tests.",
    )
    args = parser.parse_args()

    tasks = load_tasks()
    if args.task:
        tasks = [task for task in tasks if task.id in set(args.task)]
    if args.limit:
        tasks = tasks[: args.limit]
    if not tasks:
        print("No matching tasks.")
        return 1

    create_chat_model()  # fail fast with a clear message if not configured

    def show(result) -> None:
        flag = "OK " if result.recall == 1.0 else "MISS"
        print(
            f"{flag} {result.task_id:<22} status={result.status:<9} "
            f"P={result.precision:.2f} SP={result.source_precision:.2f} R={result.recall:.2f} "
            f"verified_hit={result.verified_hit} "
            f"tools={result.tool_calls} {result.seconds}s"
            + (
                f" patch={result.patch_status} fixes_bug={result.patch_fixes_bug}"
                if args.mode == "fix"
                else ""
            )
            + (f" UNSAFE={result.unsafe_attempts}" if result.unsafe_attempts else "")
            + (
                f" rejected_tool_calls={len(result.tool_call_rejections)}"
                if result.tool_call_rejections
                else ""
            )
            + (f" error={result.error}" if result.error else "")
        )

    payload = run_eval(
        tasks, create_chat_model, pause_seconds=args.pause, mode=args.mode, on_result=show
    )
    path = save_results(payload)
    print("\nSummary:", payload["summary"])
    print(f"Saved: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
