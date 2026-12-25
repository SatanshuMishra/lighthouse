import json
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lighthouse_tool.repo import Parser, Refusal, unreadable

WALK = "walk.json"
RECORD = "record.json"
CRITERIA = "criteria"
VARIANTS = "variants"


def parser() -> Parser:
    arguments = Parser(prog="lighthouse walk", add_help=False)
    arguments.add_argument("--results", required=True)
    arguments.add_argument("--record")
    arguments.add_argument("--findings")
    return arguments


def read_object(path: str) -> Dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as handle:
            value = json.load(handle)
    except OSError as error:
        raise unreadable(path, error)
    except ValueError:
        raise Refusal("{} is not JSON".format(path))
    if not isinstance(value, dict):
        raise Refusal("{} is not a JSON object".format(path))
    return value


def filled(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def text_or_null(value: Any) -> bool:
    return value is None or isinstance(value, str)


def is_criterion(entry: Any) -> bool:
    return (
        isinstance(entry, dict)
        and filled(entry.get("number"))
        and isinstance(entry.get("seen"), bool)
        and text_or_null(entry.get("path"))
        and text_or_null(entry.get("why"))
    )


def is_variant(entry: Any) -> bool:
    return isinstance(entry, dict) and filled(entry.get("name")) and text_or_null(entry.get("path")) and text_or_null(entry.get("why"))


def read_walk(results: str) -> Dict[str, Any]:
    path = os.path.join(results, WALK)
    plan = read_object(path)
    criteria, variants = plan.get(CRITERIA), plan.get(VARIANTS)
    if not isinstance(criteria, list) or not all(is_criterion(entry) for entry in criteria):
        raise Refusal("{}: criteria is a list of {{number, seen, path, why}} with seen true or false".format(path))
    if not isinstance(variants, list) or not all(is_variant(entry) for entry in variants):
        raise Refusal("{}: variants is a list of {{name, path}}".format(path))
    return plan


def record_numbers(path: str) -> Tuple[str, ...]:
    criteria = read_object(path).get(CRITERIA)
    if not isinstance(criteria, list):
        raise Refusal("{} holds no criteria".format(path))
    return tuple(str(entry["number"]) for entry in criteria if isinstance(entry, dict) and "number" in entry)


def finding_names(path: str) -> Tuple[str, ...]:
    paths = read_object(path).get("paths")
    if not isinstance(paths, list):
        raise Refusal("{} holds no paths".format(path))
    return tuple(entry["name"] for entry in paths if isinstance(entry, dict) and isinstance(entry.get("name"), str))


def census_problems(numbers: Sequence[str], recorded: Optional[Sequence[str]]) -> Tuple[str, ...]:
    repeated = tuple(
        "criterion {} has more than one entry".format(number)
        for number in dict.fromkeys(numbers)
        if numbers.count(number) > 1
    )
    if recorded is None:
        return repeated
    absent = tuple("criterion {} of the record has no entry".format(number) for number in recorded if number not in numbers)
    unknown = tuple("criterion {} is not in the record".format(number) for number in dict.fromkeys(numbers) if number not in recorded)
    return repeated + absent + unknown


def criterion_problem(entry: Dict[str, Any]) -> Optional[str]:
    if not entry["seen"]:
        return None if filled(entry.get("why")) else "criterion {} is not seen in the product and does not say why".format(entry["number"])
    if filled(entry.get("path")):
        return None
    return "criterion {} is seen in the product and names no path: plan one, unproven with its cause when nothing here can walk it".format(
        entry["number"]
    )


def variant_problem(entry: Dict[str, Any]) -> Optional[str]:
    if filled(entry.get("path")):
        return None
    return "variant {} names no path: plan one there, unproven with its cause when nothing here can visit it".format(entry["name"])


def unheld(label: str, entry: Dict[str, Any], held: Optional[Sequence[str]]) -> Optional[str]:
    if held is None or not filled(entry.get("path")) or entry["path"] in held:
        return None
    return "{} names the path '{}', which the findings do not hold".format(label, entry["path"])


def present(problems: Sequence[Optional[str]]) -> Tuple[str, ...]:
    return tuple(problem for problem in problems if problem is not None)


def problems_of(plan: Dict[str, Any], recorded: Optional[Sequence[str]], held: Optional[Sequence[str]]) -> Tuple[str, ...]:
    criteria, variants = plan[CRITERIA], plan[VARIANTS]
    return (
        census_problems([entry["number"] for entry in criteria], recorded)
        + present([criterion_problem(entry) for entry in criteria])
        + present([variant_problem(entry) for entry in variants])
        + present([unheld("criterion {}".format(entry["number"]), entry, held) for entry in criteria])
        + present([unheld("variant {}".format(entry["name"]), entry, held) for entry in variants])
    )


def report_of(plan: Dict[str, Any], problems: Sequence[str]) -> Dict[str, Any]:
    seen = [entry for entry in plan[CRITERIA] if entry["seen"]]
    return {
        "ok": not problems,
        "problems": list(problems),
        "walked": [entry["number"] for entry in seen if filled(entry.get("path"))],
        "not_walked": [entry["number"] for entry in seen if not filled(entry.get("path"))],
    }


def chosen_record(results: str) -> Optional[str]:
    held = os.path.join(results, RECORD)
    return held if os.path.isfile(held) else None


def run(argv: List[str]) -> Tuple[int, Optional[str], Optional[str]]:
    try:
        options = parser().parse_args(argv[1:])
        results = os.path.realpath(options.results)
        plan = read_walk(results)
        record = options.record or chosen_record(results)
        recorded = record_numbers(record) if record else None
        held = finding_names(options.findings) if options.findings else None
    except Refusal as refusal:
        return 2, json.dumps({"error": str(refusal)}), "lighthouse walk: {}".format(refusal)
    problems = problems_of(plan, recorded, held)
    return (1 if problems else 0), json.dumps(report_of(plan, problems)), None
