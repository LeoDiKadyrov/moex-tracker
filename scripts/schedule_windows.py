"""
Register moex_tracker pipeline as Windows Task Scheduler task.
Runs daily at 08:00 (after autorss morning run at 07:00).
Usage: .venv\Scripts\python.exe scripts\schedule_windows.py [--dry-run]
"""
import subprocess
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
PYTHON = PROJECT_DIR / ".venv" / "Scripts" / "python.exe"
PIPELINE = PROJECT_DIR / "run_pipeline.py"
TASK_NAME = "MoexTracker_daily"
SCHEDULE_TIME = "08:00"


def run(cmd: str, dry_run: bool):
    print(f"  {'[DRY]' if dry_run else '[RUN]'} {cmd}")
    if not dry_run:
        subprocess.run(cmd, shell=True, check=False)


def main():
    dry_run = "--dry-run" in sys.argv
    print(f"Project: {PROJECT_DIR}")
    print(f"Python:  {PYTHON}")
    print(f"Task:    {TASK_NAME} @ {SCHEDULE_TIME} daily\n")

    run(f'schtasks /Delete /TN "{TASK_NAME}" /F', dry_run)
    cmd = (
        f'schtasks /Create /TN "{TASK_NAME}" /TR '
        f'"{PYTHON} {PIPELINE}" '
        f'/SC DAILY /ST {SCHEDULE_TIME} /F '
        f'/SD 01/01/2026 /RL HIGHEST'
    )
    run(cmd, dry_run)
    print("\nDone. Verify:")
    print(f'  schtasks /Query /TN "{TASK_NAME}"')


if __name__ == "__main__":
    main()
