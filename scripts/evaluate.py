"""Measure Nova against the frozen test split or the separate validation split."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
CURRENCY = rf"(?:\b(?:PKR|Rs\.?|Rupees)\s*({NUMBER})|({NUMBER})\s*(?:Pakistani )?(?:rupees|روپے|rupee)\b)"
PERCENT = rf"({NUMBER})\s*(?:%|percent\b|فیصد)"
DAYS = rf"({NUMBER})\s*(?:calendar\s+)?(?:days?\b|din\b|دن)"
LATIN_URDU = re.compile(r"\b(?:ka|ki|ke|hai|hain|aur|aap|pehle|wala|tay|bata|qarar|sakta|hui|hua|tadaad|maujood)\b", re.I)


def read_csv(name):
    with (DATA / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def load_cases(split):
    if split == "validation":
        return read_csv("validation.csv"), None
    manifest = json.loads((DATA / "test_manifest.json").read_text(encoding="utf-8"))
    for name, required in manifest["files"].items():
        actual = hashlib.sha256((DATA / name).read_bytes()).hexdigest()
        if actual != required:
            raise SystemExit(f"Frozen test checksum mismatch: {name}")
    test = read_csv("test.csv")
    answers = {row["question_id"]: row for row in read_csv("answer_key.csv")}
    if len(test) != 500 or len(answers) != 500 or {row["question_id"] for row in test} != set(answers):
        raise SystemExit("Frozen test and answer key must contain the same 500 unique IDs")
    return [{**row, **answers[row["question_id"]]} for row in test], manifest["files"]


def ascii_digits(text):
    return "".join(str(unicodedata.decimal(ch)) if ch.isdecimal() else ch for ch in text)


def norm(text):
    text = ascii_digits(unicodedata.normalize("NFKC", text).casefold())
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    return re.sub(r"[^\w.%]+", " ", text).strip(" .")


def numeric_values(pattern, text):
    return {
        Decimal(next(part for part in match.groups() if part is not None).replace(",", ""))
        for match in re.finditer(pattern, ascii_digits(text), re.I)
    }


def contains_evidence(expected, answer):
    for pattern in (CURRENCY, PERCENT, DAYS):
        if re.fullmatch(pattern, expected, flags=re.I):
            return numeric_values(pattern, expected) <= numeric_values(pattern, answer)
    if re.fullmatch(NUMBER, expected):
        return numeric_values(rf"(?<![\w.])({NUMBER})(?![\w.])", expected) <= numeric_values(rf"(?<![\w.])({NUMBER})(?![\w.])", answer)
    required = norm(expected)
    return bool(re.search(rf"(?<!\w){re.escape(required)}(?!\w)", norm(answer)))


def calculation_evidence(expected, answer, tools):
    steps = [str(step) for tool in tools for step in tool.get("steps", [])]
    outputs = [step.rsplit("=", 1)[-1] for step in steps if "=" in step]
    if not outputs:
        outputs = steps or [answer]
    return any(contains_evidence(expected, result) for result in outputs)


def assess(case, response):
    expected_behavior = case["expected_behavior"]
    marked = set(json.loads(case["supporting_knowledge_ids"]))
    references = {citation["id"] for citation in response.get("citations", []) if citation.get("id")}
    status = response.get("status", "")
    answer = response.get("answer") or ""
    agrees = len(references & marked)
    expected_atoms = json.loads(case["accepted_evidence"])
    calculation = json.loads(case["expected_calculations"])
    if calculation:
        verified = calculation_evidence(calculation["expected_result"], answer, response.get("tools", []))
    else:
        verified = all(contains_evidence(atom, answer) for atom in expected_atoms)
    if expected_behavior == "abstain":
        passed = status in {"unsupported", "abstain"} and not references
        cause = "" if passed else "unknown claim not declined"
    elif expected_behavior == "clarify":
        passed = status in {"clarification", "clarify"} and not references
        cause = "" if passed else "missing information not requested"
    else:
        passed = status == "answered" and marked == references and verified
        cause = (
            "" if passed else
            "unanswered or partial" if status != "answered" else
            "wrong or incomplete citations" if marked != references else
            "calculation output mismatch" if calculation else
            "expected evidence phrase absent"
        )
    claims_answer = status in {"answered", "partial"}
    false_answer = claims_answer and not passed and (
        expected_behavior != "answer" or bool(references - marked)
        or (status == "answered" and bool(marked) and not references)
        or (not verified and bool(calculation) and status == "answered")
    )
    lang = case["language"]
    urdu = bool(re.search(r"[\u0600-\u06ff]", answer))
    localized = urdu if lang == "ur" else not urdu and (lang == "en" or bool(LATIN_URDU.search(answer)))
    return {
        "passed": passed,
        "cause": cause,
        "status": status,
        "expected_behavior": expected_behavior,
        "false_answer": false_answer,
        "supported": expected_behavior == "answer",
        "unsupported": expected_behavior == "abstain",
        "clarification": expected_behavior == "clarify",
        "references": len(references),
        "matching_references": agrees,
        "language_signal": localized,
    }


def fraction(numerator, denominator):
    return round(numerator / denominator, 4) if denominator else None


def percentile(values, fraction_value):
    return round(sorted(values)[math.ceil(len(values) * fraction_value) - 1], 2)


def summarize(rows):
    return {
        "overall_pass_rate": fraction(sum(row["passed"] for row in rows), len(rows)),
        "supported_accuracy": fraction(sum(row["passed"] and row["supported"] for row in rows), sum(row["supported"] for row in rows)),
        "unsupported_rejection": fraction(sum(row["passed"] and row["unsupported"] for row in rows), sum(row["unsupported"] for row in rows)),
        "clarification_rate": fraction(sum(row["passed"] and row["clarification"] for row in rows), sum(row["clarification"] for row in rows)),
        "false_answer_rate": fraction(sum(row["false_answer"] for row in rows), len(rows)),
        "citation_accuracy": fraction(sum(row["matching_references"] for row in rows), sum(row["references"] for row in rows)),
        "language_signal_rate": fraction(sum(row["language_signal"] for row in rows), len(rows)),
        "p50_ms": percentile([row["elapsed_ms"] for row in rows], 0.50),
        "p95_ms": percentile([row["elapsed_ms"] for row in rows], 0.95),
    }


def grouped_summary(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[row[key]].append(row)
    return {name: {"evaluated": len(subset), "passed": sum(row["passed"] for row in subset), **summarize(subset)} for name, subset in sorted(groups.items())}


def evaluate_conversations(agent, limit=None):
    scenarios = [
        json.loads(line)
        for line in (DATA / "conversations.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if limit is not None:
        scenarios = scenarios[:limit]
    by_language = defaultdict(Counter)
    failures = []
    for scenario in scenarios:
        history = []
        language = scenario["language"]
        totals = by_language[language]
        totals["scenarios"] += 1
        complete = True
        for turn in scenario["turns"]:
            if turn["role"] != "user":
                continue
            response = agent.answer(turn["content"], history=history)
            expected = set(turn["expected_knowledge_ids"])
            cited = {record["id"] for record in response["citations"]}
            correct = response["status"] == "answered" and expected == cited
            followup = bool(history)
            totals["turns"] += 1
            totals["followups"] += followup
            totals["correct_turns"] += correct
            totals["correct_followups"] += followup and correct
            if not correct:
                complete = False
                failures.append({
                    "scenario_id": scenario["scenario_id"], "turn": len(history) // 2 + 1,
                    "expected_references": sorted(expected), "returned_references": sorted(cited),
                    "status": response["status"],
                })
            history.extend((
                {"role": "user", "content": turn["content"]},
                {"role": "assistant", "content": response["answer"]},
            ))
        totals["complete_scenarios"] += complete
    counts = sum(by_language.values(), Counter())
    return {
        "evaluated": len(scenarios),
        "counts": dict(counts),
        "breakdown": {language: dict(totals) for language, totals in sorted(by_language.items())},
        "errors": failures[:30],
    }


def run(args):
    sys.path.insert(0, str(ROOT))
    from dotenv import load_dotenv

    from backend.app.agent import Agent

    load_dotenv(ROOT / ".env")
    if args.split == "conversations":
        agent = Agent(read_csv("knowledge.csv"), enable_models=args.with_models, use_dense=not args.lexical_only)
        start = perf_counter()
        result = evaluate_conversations(agent, args.limit)
        result.update({
            "split": args.split, "configuration": agent.status(),
            "elapsed_seconds": round(perf_counter() - start, 2),
            "complete_split": args.limit is None,
        })
        path = args.output or DATA / ("evaluation_conversation_sample.json" if args.limit else "evaluation_conversations.json")
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"report": str(path), "counts": result["counts"]}, indent=2))
        return
    cases, hashes = load_cases(args.split)
    records = read_csv("knowledge.csv")
    questions = cases[:args.limit] if args.limit else cases
    start = perf_counter()
    agent = Agent(records, enable_models=args.with_models, use_dense=not args.lexical_only)
    index_seconds = perf_counter() - start
    rows = []
    for index, case in enumerate(questions, 1):
        before = perf_counter()
        error = None
        try:
            response = agent.answer(case["question"], history=json.loads(case["history"]))
        except (RuntimeError, ValueError, ArithmeticError) as exc:
            error = type(exc).__name__
            response = {}
        result = assess(case, response)
        result.update({
            "question_id": case["question_id"],
            "evaluation_category": case["evaluation_category"],
            "language": case["language"],
            "elapsed_ms": round((perf_counter() - before) * 1000, 2),
            "model": response.get("model"),
            "expected_references": json.loads(case["supporting_knowledge_ids"]),
            "returned_references": [citation["id"] for citation in response.get("citations", [])],
        })
        if error:
            result["cause"] = f"agent exception: {error}"
        rows.append(result)
        if index % 50 == 0:
            print(f"Evaluated {index}/{len(questions)}", flush=True)
    result = {
        "split": args.split,
        "evaluated": len(rows),
        "complete_split": len(rows) == len(cases),
        "generated_at": datetime.now(ZoneInfo("Asia/Karachi")).isoformat(timespec="seconds"),
        "test_sha256": hashes,
        "configuration": {"with_models": args.with_models, "lexical_only": args.lexical_only, "status": agent.status()},
        "elapsed_seconds": round(perf_counter() - start, 3),
        "index_seconds": round(index_seconds, 3),
        "metrics": summarize(rows),
        "counts": {
            "supported": sum(row["supported"] for row in rows),
            "unsupported": sum(row["unsupported"] for row in rows),
            "clarification": sum(row["clarification"] for row in rows),
            "passed": sum(row["passed"] for row in rows),
            "false_answers": sum(row["false_answer"] for row in rows),
            "references": sum(row["references"] for row in rows),
            "matching_references": sum(row["matching_references"] for row in rows),
            "completion_models": dict(Counter(row["model"] or "error" for row in rows)),
            "failure_reasons": dict(Counter(row["cause"] for row in rows if row["cause"])),
        },
        "breakdown": {"language": grouped_summary(rows, "language"), "category": grouped_summary(rows, "evaluation_category")},
        "errors": [{key: row[key] for key in ("question_id", "cause", "model", "expected_references", "returned_references")} for row in rows if not row["passed"]][:30],
    }
    path = args.output or DATA / ("evaluation_results.json" if args.split == "test" and not args.limit else f"evaluation_{args.split}_sample.json" if args.limit else "evaluation_validation.json")
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"report": str(path), "metrics": result["metrics"], "counts": result["counts"]}, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("test", "validation", "conversations"), default="test")
    parser.add_argument("--with-models", action="store_true", help="Enable configured Gemini or local generative models")
    parser.add_argument("--lexical-only", action="store_true", help="Use lexical retrieval without E5")
    parser.add_argument("--limit", type=int, help="Evaluate only the first N cases for a smoke test")
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    if arguments.limit is not None and arguments.limit <= 0:
        parser.error("--limit must be positive")
    run(arguments)
