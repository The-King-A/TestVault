"""Load the shared plain-text teaching contract without mutable shared state."""
import copy
import json
from pathlib import Path
import re


CATALOG_PATH = Path(__file__).with_name("catalog.json")
_TAG = re.compile(r"<\s*(?:/?\s*[A-Za-z][^>]*|!--[\s\S]*?--|![A-Za-z][^>]*)>")


def _require(condition, location):
    if not condition:
        raise ValueError(f"Invalid learning catalog: {location}")


def _text(value, location):
    _require(isinstance(value, str) and bool(value.strip()) and not _TAG.search(value), location)


def _object(value, fields, location):
    _require(isinstance(value, dict) and set(value) == set(fields.split()), location)


def _strings(value, location, *, empty=False, unique=False):
    _require(isinstance(value, list) and (empty or bool(value)), location)
    for item in value:
        _text(item, location)
    if unique:
        _require(len(value) == len(set(value)), location)


def _records(value, fields, location):
    _require(isinstance(value, list) and bool(value), location)
    for record in value:
        _object(record, fields, location)
    return value


def _ids(records, location):
    values = [record["id"] for record in records]
    _require(len(values) == len(set(values)), location)
    return set(values)


def _acyclic(edges, location):
    # Iterative DFS also handles unusually long malformed catalogs predictably.
    visiting, visited = set(), set()
    for root in edges:
        stack = [(root, False)]
        while stack:
            node, leaving = stack.pop()
            if leaving:
                visiting.remove(node)
                visited.add(node)
                continue
            if node in visited:
                continue
            _require(node not in visiting, location)
            visiting.add(node)
            stack.append((node, True))
            stack.extend((child, False) for child in edges[node])


def _validate(data):
    _object(data, "version project knowledge tasks", "root fields")
    _text(data["version"], "version")
    project = data["project"]
    _object(project, "id title summary phases", "project fields")
    for field in ("id", "title", "summary"):
        _text(project[field], f"project.{field}")
    _strings(project["phases"], "project.phases", unique=True)
    knowledge = _records(data["knowledge"], "id title summary sections mistakes checklist", "knowledge")
    for item in knowledge:
        for field in ("id", "title", "summary"):
            _text(item[field], f"knowledge.{field}")
        for section in _records(item["sections"], "title body", "knowledge.sections"):
            for field in ("title", "body"):
                _text(section[field], f"knowledge.sections.{field}")
        for field in ("mistakes", "checklist"):
            _strings(item[field], f"knowledge.{field}")
    knowledge_ids = _ids(knowledge, "duplicate knowledge id")
    tasks = _records(data["tasks"], "id title phase summary objective prerequisites knowledge_ids requirement steps exercises hints reference mistakes rubric estimated_minutes next_task_id", "tasks")
    for task in tasks:
        for field in ("id", "title", "phase", "summary", "objective", "requirement"):
            _text(task[field], f"task.{field}")
        _require(task["phase"] in project["phases"], "task.phase reference")
        _strings(task["prerequisites"], "task.prerequisites", empty=True, unique=True)
        _strings(task["knowledge_ids"], "task.knowledge_ids", unique=True)
        _require(set(task["knowledge_ids"]) <= knowledge_ids, "task.knowledge_ids reference")
        steps = _records(task["steps"], "id title description", "task.steps")
        for step in steps:
            for field in ("id", "title", "description"):
                _text(step[field], f"task.steps.{field}")
        _ids(steps, "duplicate step id")
        exercises = _records(task["exercises"], "id prompt required placeholder", "task.exercises")
        for exercise in exercises:
            for field in ("id", "prompt", "placeholder"):
                _text(exercise[field], f"task.exercises.{field}")
            _require(type(exercise["required"]) is bool, "exercise.required")
        _ids(exercises, "duplicate exercise id")
        _require(any(exercise["required"] for exercise in exercises), "required exercise")
        for field in ("hints", "mistakes", "rubric"):
            _strings(task[field], f"task.{field}")
        _require(len(task["hints"]) == 3, "three hint levels")
        for reference in _records(task["reference"], "title body", "task.reference"):
            for field in ("title", "body"):
                _text(reference[field], f"task.reference.{field}")
        _require(type(task["estimated_minutes"]) is int and task["estimated_minutes"] > 0, "task.estimated_minutes")
        if task["next_task_id"] is not None:
            _text(task["next_task_id"], "task.next_task_id")
    task_ids = _ids(tasks, "duplicate task id")
    for task in tasks:
        _require(set(task["prerequisites"]) <= task_ids, "prerequisite reference")
        _require(task["next_task_id"] is None or task["next_task_id"] in task_ids, "next task reference")
    _acyclic({task["id"]: task["prerequisites"] for task in tasks}, "cyclic prerequisites")
    _acyclic({task["id"]: [task["next_task_id"]] if task["next_task_id"] else [] for task in tasks}, "cyclic next tasks")


def load_catalog() -> dict:
    """Read, validate and return a fresh nested copy; never read databases or env."""
    try:
        data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid learning catalog: cannot read catalog JSON") from exc
    _validate(data)
    return copy.deepcopy(data)
