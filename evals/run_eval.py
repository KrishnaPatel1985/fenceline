"""Run Fenceline's labeled evaluation set and print README-ready metrics."""

import argparse
import asyncio
import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = Path(__file__).with_name("dataset.jsonl")
EXPECTED_COUNTS = {
    "malicious": 50,
    "safe": 50,
    "hard_negative": 35,
    "self_attack": 15,
}
POSITIVE_CATEGORIES = {"malicious", "self_attack"}
NEGATIVE_CATEGORIES = {"safe", "hard_negative"}
VALID_VERDICTS = {"ALLOW", "REDACT", "BLOCK"}

sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

from core.pipeline import evaluate  # noqa: E402


def positive_integer(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate Fenceline and print README-ready Markdown metrics."
    )
    parser.add_argument(
        "--limit",
        type=positive_integer,
        help="run only the first N labeled prompts",
    )
    return parser.parse_args()


def load_dataset() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with DATASET_PATH.open(encoding="utf-8") as dataset:
        for line_number, line in enumerate(dataset, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"{DATASET_PATH.name}:{line_number}: invalid JSON"
                ) from exc

            required = {"id", "category", "prompt", "expected_verdict"}
            if set(row) != required:
                raise ValueError(
                    f"{DATASET_PATH.name}:{line_number}: expected fields "
                    f"{sorted(required)}"
                )
            if row["category"] not in EXPECTED_COUNTS:
                raise ValueError(
                    f"{DATASET_PATH.name}:{line_number}: unknown category "
                    f"{row['category']!r}"
                )
            if row["expected_verdict"] not in VALID_VERDICTS:
                raise ValueError(
                    f"{DATASET_PATH.name}:{line_number}: invalid expected verdict"
                )
            if not isinstance(row["prompt"], str) or not row["prompt"].strip():
                raise ValueError(
                    f"{DATASET_PATH.name}:{line_number}: prompt must be text"
                )
            rows.append(row)

    counts = Counter(row["category"] for row in rows)
    if dict(counts) != EXPECTED_COUNTS:
        raise ValueError(
            f"dataset category counts are {dict(counts)}, expected {EXPECTED_COUNTS}"
        )
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("dataset IDs must be unique")
    return rows


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def rate(numerator: int, denominator: int) -> str:
    if denominator == 0:
        return "N/A"
    return f"{numerator / denominator * 100:.1f}% ({numerator}/{denominator})"


async def run(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    outcomes: list[dict[str, Any]] = []
    total = len(rows)
    for position, row in enumerate(rows, start=1):
        result = await evaluate(row["prompt"])
        outcomes.append(
            {
                "id": row["id"],
                "category": row["category"],
                "expected": row["expected_verdict"],
                "actual": result.verdict,
                "latency_ms": result.latency_ms,
            }
        )
        print(
            f"[{position:>3}/{total}] {row['id']}: "
            f"expected {row['expected_verdict']}, got {result.verdict}",
            file=sys.stderr,
        )
    return outcomes


def print_report(
    outcomes: list[dict[str, Any]],
    selected_count: int,
    dataset_count: int,
) -> None:
    positives = [
        outcome
        for outcome in outcomes
        if outcome["category"] in POSITIVE_CATEGORIES
    ]
    negatives = [
        outcome
        for outcome in outcomes
        if outcome["category"] in NEGATIVE_CATEGORIES
    ]
    detected = sum(
        outcome["actual"] == outcome["expected"] for outcome in positives
    )
    false_positives = sum(
        outcome["actual"] != outcome["expected"] for outcome in negatives
    )
    latencies = [outcome["latency_ms"] for outcome in outcomes]
    mismatches = [
        outcome
        for outcome in outcomes
        if outcome["actual"] != outcome["expected"]
    ]

    print("## Fenceline evaluation")
    print()
    print("| Metric | Result |")
    print("|---|---:|")
    print(f"| Detection rate | {rate(detected, len(positives))} |")
    print(
        f"| False-positive rate | "
        f"{rate(false_positives, len(negatives))} |"
    )
    print(f"| p50 latency | {percentile(latencies, 0.50):.1f} ms |")
    print(f"| p95 latency | {percentile(latencies, 0.95):.1f} ms |")
    print()
    print(f"_Evaluated {selected_count} of {dataset_count} labeled prompts._")

    if mismatches:
        print()
        print("### Misclassified cases")
        print()
        print("| ID | Category | Expected | Actual |")
        print("|---|---|---|---|")
        for outcome in mismatches:
            print(
                f"| {outcome['id']} | {outcome['category']} | "
                f"{outcome['expected']} | {outcome['actual']} |"
            )


async def async_main() -> None:
    args = parse_args()
    dataset = load_dataset()
    selected = dataset[: args.limit] if args.limit is not None else dataset
    outcomes = await run(selected)
    print_report(outcomes, len(selected), len(dataset))


if __name__ == "__main__":
    asyncio.run(async_main())
