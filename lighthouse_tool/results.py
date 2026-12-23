import itertools
import json
import os
from typing import Optional

from lighthouse_tool.repo import Refusal

CHECKS = "checks.jsonl"
PLAN = "plan.json"
RECORD = "record.json"
CLAIM = "claim.json"
UNPROVEN_FILE = "unproven.json"
SPEC_SUFFIX = ".md"
RECORD_SUFFIX = ".record.json"


def record_beside(spec: Optional[str]) -> Optional[str]:
    if spec is None or not spec.endswith(SPEC_SUFFIX):
        return None
    path = spec[: -len(SPEC_SUFFIX)] + RECORD_SUFFIX
    return path if os.path.isfile(path) else None


def not_empty(results: str) -> Refusal:
    return Refusal(
        "the results folder {} is not empty; each launch needs a new or empty results folder of its own".format(results)
    )


def claim(results: str, run: str) -> None:
    os.makedirs(results, exist_ok=True)
    if os.listdir(results):
        raise not_empty(results)
    try:
        descriptor = os.open(os.path.join(results, CLAIM), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise not_empty(results) from None
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(json.dumps({"run": run}) + "\n")


def claimed_run(results: str) -> str:
    with open(os.path.join(results, CLAIM), encoding="utf-8") as handle:
        try:
            found = json.load(handle)
        except ValueError:
            found = None
    run = found.get("run") if isinstance(found, dict) else None
    if not isinstance(run, str) or not run or os.sep in run:
        raise Refusal("{} names no run, so the results folder {} cannot be set aside".format(CLAIM, results))
    return run


def set_aside(results: str) -> str:
    folder = os.path.realpath(results)
    first = "{}.{}".format(folder, claimed_run(folder))
    candidates = (first if number == 1 else "{}-{}".format(first, number) for number in itertools.count(1))
    target = next(path for path in candidates if not os.path.lexists(path))
    os.rename(folder, target)
    return target
