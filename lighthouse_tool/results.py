import json
import os
from typing import Optional

from lighthouse_tool.repo import Refusal

CHECKS = "checks.jsonl"
PLAN = "plan.json"
RECORD = "record.json"
CLAIM = "claim.json"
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
