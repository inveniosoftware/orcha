# SPDX-FileCopyrightText: 2026 CERN.
# SPDX-License-Identifier: MIT

"""Write a README.md that compares every model evaluated in one CI run.

Reads RESULTS_DIR/RUN_ID/<model>/*.json, as written by ``orcha evals run
--save-json``, and compares each model with its latest earlier run in
RESULTS_DIR. Uses only the standard library, so CI can run it without
installing the project.
"""

import json
import statistics
from pathlib import Path
from typing import TypedDict

from app.evals.compare_results import failure_table, fmt_change, fmt_score, label

# Mirrors the fields build_comparison_payload leaves out of the average score.
DIAGNOSTIC_FIELDS = {"creators_orcid", "creators_affiliation"}


def load_model_results(run_dir: Path) -> dict[str, dict]:
    """Return each model folder's newest results JSON, keyed by folder name."""
    results = {}
    for model_dir in sorted(path for path in run_dir.iterdir() if path.is_dir()):
        files = sorted(model_dir.glob("*.json"))
        if files:
            results[model_dir.name] = json.loads(files[-1].read_text())
    return results


def previous_results(results_dir: Path, run_id: str, model: str) -> dict | None:
    """Return the model's results from the latest run before ``run_id``."""
    earlier = sorted(
        path
        for path in results_dir.iterdir()
        if path.is_dir() and path.name < run_id and any((path / model).glob("*.json"))
    )
    return load_model_results(earlier[-1]).get(model) if earlier else None


def scores_by_item(payload: dict) -> dict[str, dict]:
    """Map each item's PDF filename to its comparison payload."""
    return {item["pdf_filename"]: item["comparison"] for item in payload["items"]}


def mean(values) -> float | None:
    """Return the mean, or None when there are no values."""
    values = list(values)
    return sum(values) / len(values) if values else None


def fmt_duration(seconds: float | None) -> str:
    """Format seconds as minutes and seconds."""
    if seconds is None:
        return "—"
    if seconds < 60:
        return f"{seconds:.1f}s".replace(".0s", "s")
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes}m {seconds:02d}s"


class Row(TypedDict):
    """One model's row in the run's leaderboard tables."""

    model: str
    run_score: float
    shared_score: float | None
    change: float | None
    own: float
    items: str
    duration: str
    median: str


def summarize(
    results_dir: Path,
    run_id: str,
    missing: dict[str, list[dict]],
    *,
    pipeline_url: str | None = None,
    pipeline_id: str | None = None,
    commit: str | None = None,
) -> str:
    """Build the README for one run."""
    results = load_model_results(results_dir / run_id)
    title = f"# Eval run {run_id}"
    if not results:
        return "\n".join(
            [title, "", "No model scored any documents.", *failure_table(missing), ""]
        )
    items = {model: scores_by_item(payload) for model, payload in results.items()}
    common = set.intersection(*(set(scored) for scored in items.values()))
    first = next(iter(results.values()))

    # Header: what was compared.
    dataset_commit = first.get("dataset_commit")
    prompt = first.get("prompt_name")
    if prompt and first.get("prompt_version") is not None:
        prompt += f" v{first['prompt_version']}"
    facts = [
        f"Pipeline [#{pipeline_id}]({pipeline_url})" if pipeline_url else None,
        f"orcha `{commit}`" if commit else None,
        f"dataset `{dataset_commit[:7]}`" if dataset_commit else None,
        f"extractor `{first['extractor']}` (pages 1–2)",
        f"prompt `{prompt}`" if prompt else None,
    ]
    lines = [title, "", " · ".join(fact for fact in facts if fact)]
    fallback = [m for m, p in results.items() if p.get("langfuse") == "unavailable"]
    if fallback:
        lines += [
            "",
            "⚠️ Langfuse was unavailable for "
            + ", ".join(fallback)
            + "; those results come from the local fallback.",
        ]

    rows: list[Row] = []
    for model, payload in results.items():
        scored = items[model]
        previous = previous_results(results_dir, run_id, model)
        change = None
        if previous:
            before = scores_by_item(previous)
            shared = scored.keys() & before.keys()
            change = mean(
                scored[name]["average_score"] - before[name]["average_score"]
                for name in shared
            )
        total = payload.get("total_items")
        durations = [
            item["duration_seconds"]
            for item in payload["items"]
            if "duration_seconds" in item
        ]
        own = payload["average_score"]
        rows.append(
            {
                "model": model,
                # Failed items count as 0; older results without a total use own.
                "run_score": own * len(scored) / total if total else own,
                "shared_score": mean(scored[name]["average_score"] for name in common),
                "change": change,
                "own": own,
                "items": f"{len(scored)}/{total}" if total else str(len(scored)),
                "duration": fmt_duration(payload.get("duration_seconds")),
                "median": fmt_duration(statistics.median(durations))
                if durations
                else "—",
            }
        )
    # Whole run: every dataset item, so completing more items counts.
    rows.sort(key=lambda row: row["run_score"], reverse=True)
    lines += [
        "",
        "## Leaderboard",
        "",
        "Failed documents count as zero.",
        "Change compares documents completed in both runs, in percentage points (pp).",
        "",
        "| Model | Score | Δ previous | Completed | Duration |",
        "|---|---:|---:|---:|---:|",
    ]
    failures = missing.copy()
    for row in rows:
        model = row["model"]
        payload = results[model]
        partial = payload["item_count"] < payload.get(
            "total_items", payload["item_count"]
        )
        if payload.get("failures"):
            failures[model] = payload["failures"]
        score = fmt_score(row["run_score"])
        if row["run_score"] == rows[0]["run_score"]:
            score = f"**{score}**"
        lines.append(
            f"| {model} | {score} | {fmt_change(row['change'])} "
            f"| {row['items']}{' ⚠️' if partial else ''} | {row['duration']} |"
        )
    lines += failure_table(failures)

    # Per-field scores on the same shared items, best per field in bold.
    models = [row["model"] for row in rows]
    fields = list(
        dict.fromkeys(
            field
            for scored in items.values()
            for comparison in scored.values()
            for field in comparison["fields"]
            if field not in DIAGNOSTIC_FIELDS
        )
    )
    lines += [
        "",
        "## Scores by field",
        "",
        f"Based on {len(common)} documents completed by all listed models.",
        "Best scores appear in bold.",
        "",
        "| Field | " + " | ".join(models) + " |",
        "|---|" + "---:|" * len(models),
    ]
    for field in fields:
        values = {
            model: mean(
                items[model][name]["fields"][field]["score"]
                for name in common
                if field in items[model][name]["fields"]
            )
            for model in models
        }
        best = max((v for v in values.values() if v is not None), default=None)
        cells = [
            f"**{fmt_score(v)}**" if v is not None and v == best else fmt_score(v)
            for v in values.values()
        ]
        lines.append(f"| {label(field)} | " + " | ".join(cells) + " |")

    # Pooled F1 per field, from the metrics saved in each results JSON.
    lines += [
        "",
        "## F1 per field",
        "",
        "Pooled over each model's completed documents.",
        "",
        "| Field | " + " | ".join(models) + " |",
        "|---|" + "---:|" * len(models),
    ]
    for field in results[models[0]]["metrics"]:
        f1 = {model: results[model]["metrics"][field]["f1"] for model in models}
        best = max(f1.values())
        cells = [
            f"**{fmt_score(v)}**" if v == best else fmt_score(v) for v in f1.values()
        ]
        lines.append(f"| {label(field)} | " + " | ".join(cells) + " |")

    lines += [
        "",
        "<details>",
        "<summary>Shared-item comparison</summary>",
        "",
        f"All listed models completed these {len(common)} documents.",
        "",
        "| Model | Score |",
        "|---|---:|",
    ]
    for row in sorted(rows, key=lambda row: row["shared_score"] or 0, reverse=True):
        lines.append(f"| {row['model']} | {fmt_score(row['shared_score'])} |")
    lines += [
        "",
        "</details>",
        "",
        "<details>",
        "<summary>Performance and timing</summary>",
        "",
        "Averages and medians exclude failed documents.",
        "",
        "| Model | Own average | Duration | Median per document |",
        "|---|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row['model']} | {fmt_score(row['own'])} "
            f"| {row['duration']} | {row['median']} |"
        )
    lines += [
        "",
        "</details>",
        "",
        "## Per-model reports",
        "",
        *(f"- [{model}]({model}/report.md)" for model in models),
        "",
    ]
    return "\n".join(lines)
