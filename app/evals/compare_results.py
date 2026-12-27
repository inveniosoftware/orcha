# SPDX-FileCopyrightText: 2026 CERN.
# SPDX-License-Identifier: MIT

from collections import defaultdict
from html import escape
from statistics import fmean

METRICS = ("precision", "recall", "f1", "accuracy")


def averages(items: list[dict]) -> dict[str, float]:
    """Average each field over the items that scored it."""
    values = defaultdict(list)
    for item in items:
        comparison = item["comparison"]
        for field, row in comparison["fields"].items():
            values[f"{field}_score"].append(row["score"])
        values["item_summary"].append(comparison["average_score"])
    return {name: fmean(scores) for name, scores in values.items()}


def format_scores(items: list[dict]) -> str:
    """Summarize scored items in the same format as Langfuse experiments."""
    scores = averages(items)
    lines = ["Average Scores:"]
    lines += [f"  • {name}: {score:.3f}" for name, score in scores.items()]
    run_average = round(scores["item_summary"], 2)
    lines += ["", "Run Evaluations:", f"  • run_average_score: {run_average:.3f}"]
    return "\n".join(lines)


def format_items(items: list[dict], total: int) -> str:
    """List each item's score and the fraction of items completed."""
    lines = []
    scores = []
    for item in items:
        name = item["pdf_filename"].split("__")[0]
        score = item["comparison"]["average_score"]
        scores.append(score)
        lines.append(f"  {name}: {score:.4f}")
    lines.append(f"Average: {fmean(scores):.4f} ({len(items)}/{total} items)")
    return "\n".join(lines)


def label(field: str) -> str:
    """Use the same field names in both reports."""
    field = field.removesuffix("_score")
    names = {
        "doi": "DOI",
        "item_summary": "Overall",
        "creators_name": "Creator names",
        "creators_orcid": "Creator ORCIDs",
        "creators_affiliation": "Creator affiliations",
    }
    base = field.removesuffix("_indexed")
    name = names.get(base, base.replace("_", " ").capitalize())
    return name if field == base else f"{name} (indexed)"


def fmt_score(value: float | None) -> str:
    """Show percentages without a trailing decimal for whole numbers."""
    return "—" if value is None else f"{value:.1%}".replace(".0%", "%")


def fmt_change(change: float | None) -> str:
    """Hide changes that round to zero at the displayed precision."""
    if change is None or not (points := round(change * 100, 1)):
        return "—"
    return f"{'🟢' if points > 0 else '🔴'} {points:+.1f} pp"


def document(filename: str) -> str:
    """Keep document identifiers within one Markdown table cell."""
    name = filename.split("__")[0].removesuffix(".pdf")
    return escape(" ".join(name.splitlines())).replace("|", r"\|")


def failure_table(failures: dict[str, list[dict]]) -> list[str]:
    """List failed documents and jobs that returned no document data."""
    if not failures:
        return []
    lines = ["", "## Failures", "", "| Model | Document | Reason |", "|---|---|---|"]
    for model, errors in sorted(failures.items()):
        if not errors:
            lines.append(f"| {model} | — | No results |")
        for error in errors:
            name = document(error["pdf_filename"])
            lines.append(f"| {model} | {name} | {error['reason']} |")
    return lines


def report(model: str, current: dict, previous: dict | None) -> str:
    """Compare completed documents and show failures separately."""
    items = current["items"]
    old = averages(previous["items"]) if previous else {}
    new = averages(items)
    changes = {key: new[key] - old[key] for key in new.keys() & old.keys()}
    score = fmt_score(new.pop("item_summary"))
    delta = fmt_change(changes.get("item_summary"))
    lines = [
        f"# {model}",
        "",
        f"**{score}** on {len(items)}/{current['total_items']} completed documents"
        + (f" · Change: {delta}" if previous else ""),
        "",
        "## Comparison with previous run" if previous else "## Scores by field",
        "",
        "| Field | Previous | Current | Change |" if previous else "| Field | Score |",
        "|---|---:|---:|---:|" if previous else "|---|---:|",
    ]
    for name in sorted(new, key=lambda key: -abs(changes.get(key, 0))):
        value = fmt_score(new[name])
        if previous:
            delta = fmt_change(changes.get(name))
            value = f"{fmt_score(old.get(name))} | {value} | {delta}"
        lines.append(f"| {label(name)} | {value} |")
    if current.get("failures"):
        lines += failure_table({model: current["failures"]})
    lines += [
        "",
        "<details>",
        "<summary>Precision, recall, F1 and accuracy</summary>",
        "",
        "| Field | Precision | Recall | F1 | Accuracy |",
        "|---|---:|---:|---:|---:|",
    ]
    for field, values in current["metrics"].items():
        before = previous.get("metrics", {}).get(field, {}) if previous else {}
        cells = []
        for metric in METRICS:
            cell = fmt_score(values[metric])
            if metric in before:
                delta = fmt_change(values[metric] - before[metric])
                if delta != "—":
                    cell += f" ({delta})"
            cells.append(cell)
        lines.append(f"| {label(field)} | {' | '.join(cells)} |")
    lines += [
        "",
        "</details>",
        "",
        "<details>",
        "<summary>Per-document scores</summary>",
        "",
        "| Document | Score |",
        "|---|---:|",
    ]
    scores = sorted(
        (i["comparison"]["average_score"], i["pdf_filename"]) for i in items
    )
    for value, filename in scores:
        lines.append(f"| {document(filename)} | {fmt_score(value)} |")
    return "\n".join([*lines, "", "</details>", ""])
