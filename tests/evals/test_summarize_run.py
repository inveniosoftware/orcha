import json

from app.evals.summarize_run import summarize


def _write(results_dir, run_id, model, scores, **run_info):
    items = [
        {
            "pdf_filename": f"{name}__doc.pdf",
            "duration_seconds": 2.0,
            "comparison": {
                "average_score": score,
                "fields": {
                    "title": {"score": score},
                    "creators_orcid": {"score": 0.0},
                },
            },
        }
        for name, score in scores.items()
    ]
    folder = results_dir / run_id / model
    folder.mkdir(parents=True)
    payload = {
        "extractor": "pdfplumber",
        "model": f"litellm/{model}",
        **run_info,
        "item_count": len(items),
        "average_score": sum(scores.values()) / len(scores),
        "metrics": {
            "title": {"f1": sum(scores.values()) / len(scores)},
        },
        "items": items,
    }
    (folder / "results.json").write_text(json.dumps(payload))


def test_summary_ranks_whole_run_and_shared_items(tmp_path):
    """Whole run credits completing items; shared items compare like for like."""
    # model-a scores worse on x and y, but alone completes item z.
    _write(
        tmp_path,
        "2026-11-15T10-00-00",
        "model-a",
        {"x": 0.2, "y": 0.2, "z": 1.0},
        total_items=3,
        duration_seconds=437,
        langfuse="unavailable",
    )
    _write(
        tmp_path,
        "2026-11-15T10-00-00",
        "model-b",
        {"x": 0.4, "y": 0.4},
        total_items=3,
        duration_seconds=65,
        failures=[{"pdf_filename": "z__doc.pdf", "reason": "Invalid PDF"}],
        langfuse="ok",
    )
    _write(tmp_path, "2026-11-01T10-00-00", "model-b", {"x": 0.3, "y": 0.3})
    # A change too small to show reads as unchanged, not as an improvement.
    _write(
        tmp_path, "2026-11-01T10-00-00", "model-a", {"x": 0.2, "y": 0.2, "z": 0.9997}
    )

    readme = summarize(tmp_path, "2026-11-15T10-00-00", missing={"model-c": []})

    whole_run, shared = readme.split("<summary>Shared-item comparison</summary>")
    # Whole run: model-b's failed item z counts as 0, so (0.4 + 0.4 + 0) / 3.
    assert "| model-a | **46.7%** | — | 3/3 | 7m 17s |" in whole_run
    assert "| model-b | 26.7% | 🟢 +10.0 pp | 2/3 ⚠️ | 1m 05s |" in whole_run
    assert "| model-b | 40% |\n| model-a | 20% |" in shared
    assert "| model-b | 40% | 1m 05s | 2s |" in shared
    assert "| Title | 20% | **40%** |" in readme
    assert "Creator ORCIDs" not in readme
    assert "Langfuse was unavailable for model-a" in readme
    assert "| model-b | z | Invalid PDF |" in readme
    assert "| model-c | — | No results |" in readme
    assert "| Title | **46.7%** | 40% |" in readme.split("## F1 per field")[1]
