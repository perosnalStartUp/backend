from __future__ import annotations

import pytest

from app.repositories.training import TrainingRepository


@pytest.mark.parametrize(
    ("object_key", "expected"),
    [
        ("datasets/user/dataset/source/source-id/file.md", True),
        ("datasets/user/dataset/processed.jsonl", False),
        ("datasets/user/dataset/raw.jsonl", False),
        ("datasets/user/dataset/dataset_manifest.json", False),
        ("adapters/user/job/v1/adapter_model.safetensors", False),
        ("datasets/user/dataset/source/source-id/", False),
    ],
)
def test_terminal_cleanup_only_accepts_temporary_source_object_keys(
    object_key: str,
    expected: bool,
) -> None:
    assert TrainingRepository._is_temporary_source_object_key(object_key) is expected
