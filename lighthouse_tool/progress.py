import json
import os
from typing import Any, Dict, List, Optional, Tuple

from lighthouse_tool import mark
from lighthouse_tool.records import json_object
from lighthouse_tool.repo import Parser, Refusal

DRIVE = "drive"
START = "start"

PathKey = Tuple[str, Optional[str]]


def parser() -> Parser:
    arguments = Parser(prog="lighthouse progress", add_help=False)
    arguments.add_argument("--results", required=True)
    return arguments


def read_marks(results: str) -> List[Dict[str, Any]]:
    try:
        with open(os.path.join(results, mark.MARKS), encoding="utf-8") as handle:
            texts = handle.read().splitlines()
    except FileNotFoundError:
        return []
    except OSError as error:
        raise Refusal("cannot read {}: {}".format(os.path.join(results, mark.MARKS), error.strerror or error))
    parsed = [json_object(text) for text in texts if text.strip()]
    return [line for line in parsed if line is not None and isinstance(line.get("step"), str) and line.get("edge") in mark.EDGES]


def without(lines: Dict[PathKey, Dict[str, Any]], key: PathKey) -> Dict[PathKey, Dict[str, Any]]:
    return {held: line for held, line in lines.items() if held != key}


def driven(lines: List[Dict[str, Any]]) -> Tuple[Dict[PathKey, Dict[str, Any]], Dict[PathKey, Dict[str, Any]]]:
    ended: Dict[PathKey, Dict[str, Any]] = {}
    driving: Dict[PathKey, Dict[str, Any]] = {}
    for line in lines:
        if line["step"] != DRIVE or not isinstance(line.get("path"), str):
            continue
        key = (line["path"], line.get("build"))
        if line["edge"] == START:
            ended, driving = without(ended, key), {**without(driving, key), key: line}
        else:
            ended, driving = {**without(ended, key), key: line}, without(driving, key)
    return ended, driving


def progress_of(lines: List[Dict[str, Any]]) -> Dict[str, Any]:
    ended, driving = driven(lines)
    return {
        "step": lines[-1]["step"] if lines else None,
        "paths": [
            {"name": name, "build": build, "outcome": line.get("outcome"), "saw": line.get("saw")}
            for (name, build), line in ended.items()
        ],
        "driving": [{"name": name, "build": build} for name, build in driving],
    }


def run(argv: List[str]) -> Tuple[int, Optional[str], Optional[str]]:
    try:
        options = parser().parse_args(argv[1:])
        report = progress_of(read_marks(os.path.realpath(options.results)))
    except Refusal as refusal:
        return 2, json.dumps({"error": str(refusal)}), "lighthouse progress: {}".format(refusal)
    return 0, json.dumps(report), None
