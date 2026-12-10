"""Measure the active loopback llama.cpp model independently of curated test data."""

import argparse
import json
import os
import statistics
from pathlib import Path
from time import perf_counter

import httpx
import psutil

CASES = (
    ("Which public office should a student contact? Evidence: The registrar handles academic records.", "registrar"),
    ("What percentage is required? Evidence: Attendance requires at least 75%.", "75"),
    ("The fact says 'The lab has 18 workstations.' How many workstations are there?", "18"),
    ("Question: What does the map cost? Evidence: No map pricing exists. Return unknown as the answer.", "unknown"),
    ("Source says the bus departs at 07:45. When does the bus depart?", "07:45"),
    ("Source says that timetable changes must be filed with the Registrar. Timetable change kahan file karun?", "registrar"),
    ("ثبوت: لائبریری 09:00 پر کھلتی ہے۔ یہ کب کھلتی ہے؟", "09:00"),
    ("Source says two submitted files are required. How many files must be submitted?", "two"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, help="PID of the running llama-server process to sample RSS")
    parser.add_argument("--port", type=int, default=8091, help="Loopback llama-server port")
    parser.add_argument("--output", type=Path, default=Path("docs/offline_benchmark.json"))
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Use a loopback port between 1024 and 65535.")
    process = psutil.Process(args.pid) if args.pid else None
    rows = []
    local_token = os.getenv("NOVA_LOCAL_API_KEY")
    headers = {"Authorization": f"Bearer {local_token}"} if local_token else {}
    with httpx.Client(base_url=f"http://127.0.0.1:{args.port}/v1", headers=headers, timeout=40, trust_env=False) as client:
        response = client.get("/models")
        response.raise_for_status()
        model = response.json()["data"][0]["id"]
        for prompt, expected in CASES:
            start = perf_counter()
            response = client.post(
                "/chat/completions",
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": "Use only the evidence. Answer with one short value as JSON {\"answer\":\"value\"}."},
                        {"role": "user", "content": prompt},
                    ],
                    "response_format": {"type": "json_object"},
                    "temperature": 0,
                    "max_tokens": 48,
                },
            )
            response.raise_for_status()
            result = response.json()
            text = result["choices"][0]["message"]["content"]
            try:
                answer = json.loads(text).get("answer", "")
            except (AttributeError, ValueError):
                answer = ""
            normalized = str(answer).casefold().strip().strip(".")
            passed = expected in normalized and not (expected.isdigit() and any(ch.isdigit() for ch in normalized.replace(expected, "")))
            if expected == "two":
                passed = normalized in ("two", "2", "two files", "2 files")
            rows.append({
                "expected": expected, "answer": answer, "passed": passed,
                "elapsed_ms": round(1000 * (perf_counter() - start), 2),
                "generated_tokens": result.get("usage", {}).get("completion_tokens"),
                "rss_mib": round(process.memory_info().rss / 1024**2, 2) if process else None,
            })
    memory = [row["rss_mib"] for row in rows if row["rss_mib"] is not None]
    result = {
        "model": model, "cases": len(rows), "passed": sum(row["passed"] for row in rows),
        "median_latency_ms": statistics.median(row["elapsed_ms"] for row in rows),
        "sampled_peak_rss_mib": max(memory) if memory else None,
        "rows": rows,
    }
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "rows"}, indent=2))


if __name__ == "__main__":
    main()

