# SPDX-FileCopyrightText: 2026 CERN.
# SPDX-License-Identifier: MIT

"""Decide whether a scheduled eval run is worth running, and record each run.

Usage: python -m app.evals.run_state --results-repo URL [--force] > outputs.env

Prints DATASET_COMMIT, CODE_TREE and EVALS_RUN (1 or 0) as KEY=value lines, the
format of a GitLab dotenv report and of GitHub's $GITHUB_OUTPUT, and the reason
on stderr. The results repository token comes from $EVAL_RESULTS_TOKEN.
app.evals.publish records each run in run.json, which the next check compares
with. Uses only the standard library, so CI can run it without installing the
project.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

# What the evals run; commits touching only docs or tests don't trigger one.
CODE_PATHS = ["app", "pyproject.toml", "uv.lock", ".gitlab-ci.yml"]
RESULTS_REPO = Path("eval-results-repo")


def clone_results_repo(repo: str) -> None:
    """Clone the results repository, which keeps every run, into RESULTS_REPO."""
    # Keep the token out of the command line, where CI logs could show it.
    host_path = repo.removeprefix("https://")
    url = f"https://oauth2:{os.environ['EVAL_RESULTS_TOKEN']}@{host_path}"
    subprocess.run(["git", "clone", "--depth", "1", url, RESULTS_REPO], check=True)


def current_inputs() -> dict:
    """Return the synced dataset commit and a fingerprint of CODE_PATHS at HEAD."""
    cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    state_path = cache / "orcha-eval-dataset/dataset/.dataset-state.json"
    state = json.loads(state_path.read_text())
    # The CI image runs as root in a checkout it doesn't own.
    tree = subprocess.run(
        ["git", "-c", f"safe.directory={Path.cwd()}", "ls-tree", "HEAD", *CODE_PATHS],
        capture_output=True,
        check=True,
    ).stdout
    return {
        "code_tree": hashlib.sha1(tree).hexdigest(),
        "dataset_commit": state["dataset_git_commit"],
    }


def failed_models(run_dir: Path, missing: list[str]) -> list[str]:
    """Return models without results or with failed items in this run."""
    failed = set(missing)
    for model_dir in (path for path in run_dir.iterdir() if path.is_dir()):
        for path in model_dir.glob("*.json"):
            payload = json.loads(path.read_text())
            if payload.get("item_count", 0) < payload.get("total_items", 0):
                failed.add(model_dir.name)
    return sorted(failed)


def record(results_dir: Path, run_id: str, inputs: dict, missing: list[str]) -> None:
    """Write run.json for one run."""
    run_dir = results_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    state = {**inputs, "failed_models": failed_models(run_dir, missing)}
    (run_dir / "run.json").write_text(json.dumps(state, indent=2) + "\n")


def check(results_dir: Path, inputs: dict) -> tuple[bool, str]:
    """Return whether to run, and why."""
    runs = sorted(results_dir.glob("*/run.json")) if results_dir.is_dir() else []
    if not runs:
        return True, "no recorded run"
    last = json.loads(runs[-1].read_text())
    last_id = runs[-1].parent.name
    if {key: last.get(key) for key in inputs} != inputs:
        return True, f"code or dataset changed since run {last_id}"
    failed = last["failed_models"]
    if not failed:
        return False, f"nothing changed since run {last_id}, which had no failures"
    if len(runs) > 1:
        before = json.loads(runs[-2].read_text())
        same_inputs = {key: before.get(key) for key in inputs} == inputs
        if same_inputs and before["failed_models"] == failed:
            return False, (
                f"nothing changed and the last two runs failed the same models: "
                f"{', '.join(failed)}"
            )
    return True, f"retrying run {last_id}, which failed {', '.join(failed)}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--results-repo", required=True, help="HTTPS clone URL.")
    parser.add_argument("--force", action="store_true", help="Run even if unchanged.")
    args = parser.parse_args()
    inputs = current_inputs()
    if args.force:
        should_run, reason = True, "forced"
    else:
        clone_results_repo(args.results_repo)
        should_run, reason = check(RESULTS_REPO / "results", inputs)
    print(f"DATASET_COMMIT={inputs['dataset_commit']}")
    print(f"CODE_TREE={inputs['code_tree']}")
    print(f"EVALS_RUN={int(should_run)}")
    verb = "Running" if should_run else "Skipping"
    print(f"{verb} evals: {reason}", file=sys.stderr)
