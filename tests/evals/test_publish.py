import json

from app.evals.publish import publish


def _out(root, model, score, done=2, total=2):
    out = root / model
    out.mkdir(parents=True)
    payload = {
        "extractor": "pdfplumber",
        "model": model,
        "item_count": done,
        "total_items": total,
        "failures": [
            {"pdf_filename": f"{n}.pdf", "reason": "Timeout (120s)"}
            for n in range(done, total)
        ],
        "average_score": score,
        "metrics": {
            "title": {
                "precision": score,
                "recall": score,
                "f1": score,
                "accuracy": score,
            }
        },
        "items": [
            {
                "pdf_filename": f"{n}.pdf",
                "comparison": {
                    "average_score": score,
                    "fields": {"title": {"score": score}},
                },
            }
            for n in range(done)
        ],
    }
    (out / "results.json").write_text(json.dumps(payload))


def test_publish_compares_json_and_records_failures(tmp_path):
    """A zero score is publishable, but zero completed items are not."""
    results_dir = tmp_path / "results"
    output = tmp_path / "eval-out"
    _out(results_dir / "2026-12-01T00-00-00", "a", 0.4)
    _out(output, "a", 0.0, done=1)
    _out(output, "b", 0.0, done=0)
    (output / "b/results.md").write_text("Average Scores:\n")

    assert (
        publish(
            results_dir,
            "2026-12-02T00-00-00",
            {"code_tree": "c1", "dataset_commit": "d1"},
            output=output,
        )
        == 1
    )

    run_dir = results_dir / "2026-12-02T00-00-00"
    report = (run_dir / "a/report.md").read_text()
    assert "| Title | 40% | 0% | 🔴 -40.0 pp |" in report
    assert "| Title | 0% (🔴 -40.0 pp) |" in report
    assert "| a | 1 | Timeout (120s) |" in report
    assert "Average Scores:" not in report
    assert (run_dir / "a/results.json").exists()
    assert not (run_dir / "b").exists()
    readme = (run_dir / "README.md").read_text()
    assert "| b | 0 | Timeout (120s) |" in readme
    assert "| a | 1 | Timeout (120s) |" in readme
    state = json.loads((run_dir / "run.json").read_text())
    assert state == {
        "code_tree": "c1",
        "dataset_commit": "d1",
        "failed_models": ["a", "b"],
    }
