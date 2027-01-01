# SPDX-FileCopyrightText: 2026 CERN.
# SPDX-License-Identifier: MIT

"""Publish one CI run's eval results to the results repository.

Usage: python -m app.evals.publish --results-repo URL --run-id TIMESTAMP
    --code-tree HASH --dataset-commit SHA [--pipeline-url URL --pipeline-id ID
    --commit SHA]

Reads each model's eval-out/<model>/ folder, compares it with the model's
previous report, and pushes one commit with all models, a cross-model README and
run.json. The results repository token comes from $EVAL_RESULTS_TOKEN. Uses
only the standard library, so CI can run it without installing the project.
"""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from app.evals.compare_results import report
from app.evals.run_state import RESULTS_REPO, clone_results_repo, record
from app.evals.summarize_run import previous_results, summarize

EVAL_OUT = Path("eval-out")


def publish(
    results_dir: Path,
    run_id: str,
    inputs: dict,
    header: dict | None = None,
    *,
    output: Path = EVAL_OUT,
) -> int:
    """Copy every model with scores into RUN_ID and return how many there were."""
    run_dir = results_dir / run_id
    published = 0
    missing = {}
    for out in sorted(path for path in output.glob("*") if path.is_dir()):
        model = out.name
        path = max(out.glob("*.json"), default=None)
        try:
            current = json.loads(path.read_text()) if path else None
        except json.JSONDecodeError as error:
            print(f"Unreadable results for {model}: {error}", file=sys.stderr)
            current = None
        if not path or not current or not current["item_count"]:
            missing[model] = current.get("failures", []) if current else []
            continue
        model_dir = run_dir / model
        model_dir.mkdir(parents=True)
        previous = previous_results(results_dir, run_id, model)
        (model_dir / "report.md").write_text(report(model, current, previous))
        shutil.copy(path, model_dir)
        published += 1

    # Record even when every model failed, so the next run can tell whether
    # retrying is worth it.
    record(results_dir, run_id, inputs, list(missing))
    (run_dir / "README.md").write_text(
        summarize(results_dir, run_id, missing, **(header or {}))
    )
    return published


def git(*args: str) -> None:
    """Run git in the cloned results repository."""
    subprocess.run(["git", "-C", str(RESULTS_REPO), *args], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--results-repo", required=True, help="HTTPS clone URL.")
    parser.add_argument("--run-id", required=True, help="ISO time the run started.")
    parser.add_argument("--code-tree", required=True)
    parser.add_argument("--dataset-commit", required=True)
    parser.add_argument("--pipeline-url")
    parser.add_argument("--pipeline-id")
    parser.add_argument("--commit", help="orcha commit shown in the README.")
    args = parser.parse_args()
    # Results folder name, e.g. 2026-12-27T02:00:00Z -> 2026-12-27T02-00-00
    run_id = args.run_id.removesuffix("Z").replace(":", "-")
    clone_results_repo(args.results_repo)
    published = publish(
        RESULTS_REPO / "results",
        run_id,
        {"code_tree": args.code_tree, "dataset_commit": args.dataset_commit},
        {
            "pipeline_url": args.pipeline_url,
            "pipeline_id": args.pipeline_id,
            "commit": args.commit,
        },
    )
    git("config", "user.name", "Orcha CI")
    git("config", "user.email", "orcha-ci@gitlab.cern.ch")
    git("add", "results")
    git("commit", "-m", f"Add eval results: {run_id}")
    git("push")
    if not published:
        sys.exit("No model produced results")
