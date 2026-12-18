# SPDX-FileCopyrightText: 2026 CERN.
# SPDX-License-Identifier: MIT

"""Langfuse dataset management."""

import json
import math
import random
from collections import defaultdict
from pathlib import Path
from typing import Any


def _expected_output_from_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """Map dataset metadata to the expected output schema."""
    title = metadata.get("title")
    if not title:
        title = metadata.get("titles")
    journal = metadata.get("journal") or {}

    return {
        "title": title,
        "description": metadata.get("description")
        or metadata.get("abstract")
        or metadata.get("abstracts"),
        "creators": metadata.get("creators") or metadata.get("authors") or [],
        "doi": metadata.get("doi"),
        "publication_date": metadata.get("publication_date"),
        "journal_name": journal.get("title"),
        # Print and online ISSN: either one is counted as a match.
        "journal_issn": [issn["value"] for issn in metadata.get("issn") or []],
        "journal_volume": journal.get("volume"),
        "journal_issue": journal.get("issue"),
        "journal_pages": journal.get("pages"),
        "journal_article_number": journal.get("article_number"),
    }


def load_local_dataset(dataset_root: Path, dataset_name: str) -> list[dict[str, Any]]:
    """Load dataset items from local metadata files."""
    items = []
    metadata_dir = dataset_root / "metadata"
    if not metadata_dir.exists():
        metadata_dir = dataset_root / "Metadata"

    if not metadata_dir.exists():
        raise FileNotFoundError(
            f"Could not find metadata directory under {dataset_root}"
        )

    for meta_path in metadata_dir.rglob("*.json"):
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        file_paths = metadata.get("file_paths")
        if not file_paths:
            continue

        # Use first file listed
        pdf_path = dataset_root / file_paths[0]
        if not pdf_path.exists():
            continue
        pdf_parts = Path(file_paths[0]).parts
        category = pdf_parts[1] if len(pdf_parts) > 1 else "unknown"

        items.append(
            {
                "id": f"{Path(file_paths[0]).name}_{dataset_name}",
                "input": {
                    "record_id": meta_path.stem,
                    "category": category,
                    "metadata_file": str(meta_path.relative_to(metadata_dir)),
                    "pdf_path": file_paths[0],
                },
                "expected_output": _expected_output_from_metadata(metadata),
            }
        )

    return items


# Dataset categories by file-name prefix, e.g. ART_100000__....pdf is in Articles/.
CATEGORIES = {
    "ART": "Articles",
    "BOK": "Book",
    "BKC": "Book_chapter",
    "CFP": "Conference_papers",
    "EXN": "Experiment_note",
    "PST": "Poster",
    "PRP": "Preprint",
    "RPT": "Reports",
    "SLD": "Slides",
    "THS": "Thesis",
}


def filter_categories(items: list[dict], categories: list[str] | None) -> list[dict]:
    """Keep only items in ``categories``, by name or prefix (Articles or ART).

    Every item is kept when no categories are given.
    """
    if not categories:
        return items
    # Turn prefixes into names (ART -> Articles). Full names stay as they are.
    names = [CATEGORIES.get(c, c) for c in categories]
    for name in names:
        if name not in CATEGORIES.values():
            raise ValueError(
                f"Unknown category: {name}. Run `orcha evals run --help` to list them."
            )
    return [item for item in items if item["input"]["category"] in names]


def sample_items(
    items: list[dict[str, Any]],
    samples: int | None,
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Return a random subset, sampled proportionally by category."""
    if samples is None or samples >= len(items):
        return items

    items_by_category = defaultdict(list)
    for item in items:
        items_by_category[item["input"]["category"]].append(item)

    category_counts = {}
    for category, category_items in items_by_category.items():
        expected_count = samples * len(category_items) / len(items)
        category_counts[category] = (
            math.floor(expected_count),
            expected_count,
        )

    categories_by_remainder = sorted(
        category_counts.items(),
        key=lambda x: x[1][1] % 1,
        reverse=True,
    )

    remaining_samples = samples - sum(count[0] for _, count in categories_by_remainder)

    selected = []
    rng = random.Random(seed)
    for category, (count, _) in categories_by_remainder:
        if remaining_samples > 0:
            count += 1
            remaining_samples -= 1

        selected.extend(rng.sample(items_by_category[category], count))

    rng.shuffle(selected)
    return selected[:samples]


def get_or_create_langfuse_dataset(
    langfuse: Any,
    dataset_name: str,
    dataset_items: list[dict[str, Any]],
) -> Any:
    """Get or create a Langfuse dataset and return its copies of ``dataset_items``."""
    from langfuse.api import NotFoundError

    try:
        langfuse_dataset = langfuse.get_dataset(name=dataset_name)
        existing_ids = {item.id for item in langfuse_dataset.items}
    except NotFoundError:
        langfuse.create_dataset(name=dataset_name, description="Evaluation Dataset")
        existing_ids = set()

    for item in dataset_items:
        if item["id"] not in existing_ids:
            langfuse.create_dataset_item(
                dataset_name=dataset_name,
                id=item["id"],
                input=item["input"],
                expected_output=item["expected_output"],
            )

    langfuse_dataset = langfuse.get_dataset(name=dataset_name)

    items_by_id = {item.id: item for item in langfuse_dataset.items}
    return [items_by_id[item["id"]] for item in dataset_items]
