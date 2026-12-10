"""Fit the abstention threshold on validation data only."""

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.app.retrieval import Retriever


def read(name):
    with (ROOT / "data" / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def measure(rows, retriever):
    examples = []
    for row in rows:
        question = row["question"]
        kind = row.get("expected_behavior", "").lower()
        category = row.get("evaluation_category", "")
        if kind in ("clarify", "clarification", "blocked") or category in ("numerical", "contextual", "multi-question"):
            continue
        expected = kind in ("answered", "answer")
        matches = retriever.rank(question, 1)
        score = retriever.feature(matches[0]) if matches else 0
        ids = set(json.loads(row["supporting_knowledge_ids"]))
        correct = bool(matches and matches[0][4]["id"] in ids)
        examples.append((score, expected, correct))
    positives = sum(expected for _, expected, _ in examples)
    negatives = len(examples) - positives
    if not positives or not negatives:
        raise ValueError(f"Validation must contain both answerable and unsupported requests, got {positives=} {negatives=}")
    thresholds = {score for score, _, _ in examples} | {max(score for score, _, _ in examples) + .01}
    choices = []
    for threshold in thresholds:
        recall = sum(score >= threshold and expected and correct for score, expected, correct in examples) / positives
        reject = sum(score < threshold and not expected for score, expected, _ in examples) / negatives
        choices.append((reject >= .95, recall if reject >= .95 else reject, reject, threshold, recall))
    _, _, rejection, threshold, recall = max(choices)
    return {
        "threshold": round(threshold, 8), "validation_recall": round(recall, 4),
        "validation_unsupported_rejection": round(rejection, 4), "validation_examples": len(examples),
        "positive_examples": positives, "negative_examples": negatives,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lexical-only", action="store_true")
    args = parser.parse_args()
    records, validation = read("knowledge.csv"), read("validation.csv")
    modes = [Retriever(records, use_dense=False)]
    if not args.lexical_only:
        dense = Retriever(records, use_dense=True)
        if dense.encoder:
            modes.append(dense)
        else:
            print(f"Encoder unavailable: {dense.dense_issue}")
    path = ROOT / "data" / "retrieval_calibration.json"
    output = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    output.update({item.mode: measure(validation, item) for item in modes})
    path.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()

