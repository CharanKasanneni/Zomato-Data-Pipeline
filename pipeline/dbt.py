"""Run dbt commands for the zomato dbt project.

run_dbt calls dbt in the same process with dbtRunner.
Tests and other code that open the DuckDB file after dbt must use
the command line instead: "python -m pipeline.dbt <dbt args>".
The command line runs dbt in a separate process. Thus the DuckDB file
is closed when the process stops.
"""
from __future__ import annotations

import os
import sys

from dbt.cli.main import dbtRunner

from pipeline.settings import Paths, get_paths


class DbtStepError(Exception):
    """A dbt command did not succeed."""

    def __init__(self, args_list: list[str], message: str) -> None:
        self.args_list = list(args_list)
        self.message = message
        super().__init__(f"dbt {' '.join(self.args_list)} failed: {message}")


def run_dbt(args: list[str], paths: Paths) -> None:
    """Run one dbt command for the project in paths.dbt_dir.

    The function sets ZOMATO_DUCKDB_PATH and the working directory for the
    call. It restores both values after the call.
    The function raises DbtStepError if dbt does not succeed.
    """
    full_args = list(args) + [
        "--project-dir", str(paths.dbt_dir),
        "--profiles-dir", str(paths.dbt_dir),
    ]
    paths.db_path.parent.mkdir(parents=True, exist_ok=True)
    old_env = os.environ.get("ZOMATO_DUCKDB_PATH")
    old_cwd = os.getcwd()
    os.environ["ZOMATO_DUCKDB_PATH"] = str(paths.db_path)
    os.chdir(paths.root)
    try:
        result = dbtRunner().invoke(full_args)
    finally:
        os.chdir(old_cwd)
        if old_env is None:
            os.environ.pop("ZOMATO_DUCKDB_PATH", None)
        else:
            os.environ["ZOMATO_DUCKDB_PATH"] = old_env
    if not result.success:
        message = str(result.exception) if result.exception else "dbt reported failures"
        raise DbtStepError(full_args, message)


def main(argv: list[str] | None = None) -> int:
    """Run the command line interface. Return 0 on success and 1 on failure."""
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        run_dbt(args, get_paths())
    except DbtStepError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
