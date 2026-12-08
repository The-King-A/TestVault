"""The versioned catalog is the shared API contract, not an answer grader."""
import copy
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1] / "app" / "learning"


def test_catalog_module_exists_before_contract_tests():
    assert (ROOT / "catalog.py").is_file(), "Task 1 catalog loader is not implemented"


def loader():
    from back.app.learning import catalog
    return catalog


def test_exact_contract_and_substantive_teaching():
    data = loader().load_catalog()
    assert set(data) == {"version", "project", "knowledge", "tasks"}
    assert set(data["project"]) == {"id", "title", "summary", "phases"}
    assert len(data["tasks"]) == 6
    assert len(data["knowledge"]) >= 6
    task_fields = {"id", "title", "phase", "summary", "objective", "prerequisites", "knowledge_ids", "requirement", "steps", "exercises", "hints", "reference", "mistakes", "rubric", "estimated_minutes", "next_task_id"}
    for knowledge in data["knowledge"]:
        assert set(knowledge) == {"id", "title", "summary", "sections", "mistakes", "checklist"}
        assert len(knowledge["sections"]) >= 3
        assert sum(len(s["body"]) for s in knowledge["sections"]) >= 500
        assert len(knowledge["mistakes"]) >= 3
        assert len(knowledge["checklist"]) >= 3
    for index, task in enumerate(data["tasks"]):
        assert set(task) == task_fields
        assert len(task["hints"]) == 3
        assert len(task["steps"]) >= 3
        assert len(task["exercises"]) >= 2
        assert any(e["required"] for e in task["exercises"])
        assert len(task["requirement"]) >= 220
        assert sum(len(r["body"]) for r in task["reference"]) >= 650
        assert len(task["mistakes"]) >= 3
        assert len(task["rubric"]) >= 3
        assert task["next_task_id"] == (data["tasks"][index + 1]["id"] if index < 5 else None)
        assert task["prerequisites"] == ([data["tasks"][index - 1]["id"]] if index else [])
        assert "退款" in task["requirement"] and "超时" in task["requirement"]


def test_returns_independent_nested_copies():
    first = loader().load_catalog()
    expected = copy.deepcopy(first)
    first["tasks"][0]["steps"][0]["title"] = "changed"
    first["knowledge"][0]["sections"].clear()
    first["project"]["phases"].clear()
    assert loader().load_catalog() == expected


def invalid_catalog(tmp_path, monkeypatch, change):
    module = loader()
    data = module.load_catalog()
    change(data)
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(module, "CATALOG_PATH", path)
    with pytest.raises(ValueError):
        module.load_catalog()


@pytest.mark.parametrize("change", [
    lambda d: d.update(extra=True),
    lambda d: d.pop("version"),
    lambda d: d.update(version=" "),
    lambda d: d.update(tasks=[]),
    lambda d: d["project"].update(phases=[]),
    lambda d: d["tasks"][0].update(title=" "),
    lambda d: d["tasks"][0].update(phase="missing"),
    lambda d: d["tasks"][1].update(id=d["tasks"][0]["id"]),
    lambda d: d["knowledge"][1].update(id=d["knowledge"][0]["id"]),
    lambda d: d["tasks"][0].update(knowledge_ids=["missing"]),
    lambda d: d["tasks"][0].update(prerequisites=["missing"]),
    lambda d: d["tasks"][0].update(prerequisites=[d["tasks"][1]["id"]]),
    lambda d: d["tasks"][0].update(next_task_id="missing"),
    lambda d: d["tasks"][0].update(next_task_id=d["tasks"][0]["id"]),
    lambda d: d["tasks"][1].update(next_task_id=d["tasks"][0]["id"]),
    lambda d: d["tasks"][0].update(estimated_minutes=True),
    lambda d: d["tasks"][0].update(estimated_minutes=0),
    lambda d: d["tasks"][0]["exercises"][0].update(required="true"),
    lambda d: d["tasks"][0]["exercises"][1].update(id=d["tasks"][0]["exercises"][0]["id"]),
    lambda d: d["tasks"][0]["steps"][1].update(id=d["tasks"][0]["steps"][0]["id"]),
    lambda d: d["tasks"][0].update(hints=["only one"]),
    lambda d: d["knowledge"][0]["sections"][0].update(body="<script>alert(1)</script>"),
    lambda d: d["tasks"][0].update(summary="<b>HTML</b>"),
    lambda d: d["tasks"][0].update(rubric=[""]),
    lambda d: d["tasks"][0].update(knowledge_ids=[d["knowledge"][0]["id"]] * 2),
    lambda d: d["tasks"][1].update(prerequisites=[d["tasks"][0]["id"]] * 2),
])
def test_loader_rejects_invalid_schema_and_references(tmp_path, monkeypatch, change):
    invalid_catalog(tmp_path, monkeypatch, change)


def test_invalid_json_has_clear_catalog_error(tmp_path, monkeypatch):
    module = loader()
    path = tmp_path / "broken.json"
    path.write_text("{", encoding="utf-8")
    monkeypatch.setattr(module, "CATALOG_PATH", path)
    with pytest.raises(ValueError, match="catalog"):
        module.load_catalog()
