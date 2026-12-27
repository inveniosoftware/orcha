import json

import pytest

from app.evals.run import save_local_results
from app.evals.run_state import check, record

INPUTS = {"code_tree": "c1", "dataset_commit": "d1"}


def _run(results_dir, run_id, models, inputs=INPUTS, missing=()):
    """Write one run: models maps name to (completed, total) items."""
    for model, (done, total) in models.items():
        folder = results_dir / run_id / model
        folder.mkdir(parents=True)
        payload = {"item_count": done, "total_items": total}
        (folder / "results.json").write_text(json.dumps(payload))
    record(results_dir, run_id, inputs, list(missing))


def test_record_lists_missing_models_and_models_with_failed_items(tmp_path):
    """A model fails when its job left no results or it failed some items."""
    _run(tmp_path, "r1", {"a": (3, 3), "b": (2, 3)}, missing=["c"])
    state = json.loads((tmp_path / "r1" / "run.json").read_text())
    assert state == {**INPUTS, "failed_models": ["b", "c"]}


@pytest.mark.parametrize(
    ("runs", "expected"),
    [
        # Nothing recorded yet.
        ([], True),
        # Clean run with the same inputs.
        ([({"a": (3, 3)}, INPUTS)], False),
        # Clean run, but the code changed since.
        ([({"a": (3, 3)}, {**INPUTS, "code_tree": "c0"})], True),
        # Clean run, but the dataset changed since.
        ([({"a": (3, 3)}, {**INPUTS, "dataset_commit": "d0"})], True),
        # First failure at these inputs: retry.
        ([({"a": (2, 3)}, INPUTS)], True),
        # Same failure twice at these inputs: stop.
        ([({"a": (2, 3)}, INPUTS), ({"a": (1, 3)}, INPUTS)], False),
        # The retry failed a different model: retry again.
        ([({"a": (2, 3)}, INPUTS), ({"b": (2, 3)}, INPUTS)], True),
        # Same failures, but the earlier one ran other inputs: retry.
        (
            [({"a": (2, 3)}, {**INPUTS, "code_tree": "c0"}), ({"a": (2, 3)}, INPUTS)],
            True,
        ),
    ],
)
def test_check(tmp_path, runs, expected):
    """Run when inputs changed or the failures are new; skip otherwise."""
    for index, (models, inputs) in enumerate(runs):
        _run(tmp_path, f"2026-12-{10 + index}", models, inputs)
    # Folders without run.json predate this check and are ignored.
    (tmp_path / "2026-12-30" / "a").mkdir(parents=True)
    assert check(tmp_path, INPUTS)[0] is expected


def test_saved_results_keep_run_info(tmp_path):
    """run_state needs total_items in the saved JSON to spot failed items."""
    path = save_local_results(
        [], tmp_path, "pdfplumber", "m", run_info={"total_items": 3}
    )
    assert json.loads(path.read_text())["total_items"] == 3
