"""Declared-workload latency benchmark against a running API.

Usage (from the project root, with the stack running and the tables empty):

    P17_API_KEY=... python eval/latency_bench.py --base http://127.0.0.1:8217 \
        --writes 200 --recalls 300 --concurrency 8 --out eval/results.json

The workload is fixed and written into the results file, so a run can be repeated and compared.
Writes use unique content (no supersession) and one Idempotency-Key each. Recalls rotate through
five questions. Latency is measured client-side, including HTTP and JSON.
"""

import argparse
import asyncio
import json
import os
import statistics
import time
from datetime import UTC, datetime

import httpx

QUESTIONS = [
    "How is annual leave accrued?",
    "What receipts are needed for expenses?",
    "Does travel need approval before booking?",
    "When is the office closed?",
    "Who approves exceptions to the leave rule?",
]


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(fraction * (len(ordered) - 1))))
    return ordered[index]


def summarise(name: str, samples: list[float], errors: int, wall_seconds: float) -> dict:
    ms = [value * 1000 for value in samples]
    return {
        "operation": name,
        "requests": len(samples) + errors,
        "errors": errors,
        "p50_ms": round(percentile(ms, 0.50), 2),
        "p95_ms": round(percentile(ms, 0.95), 2),
        "p99_ms": round(percentile(ms, 0.99), 2),
        "mean_ms": round(statistics.fmean(ms), 2) if ms else 0.0,
        "throughput_rps": round((len(samples) + errors) / wall_seconds, 2) if wall_seconds else 0.0,
    }


async def run(args: argparse.Namespace) -> dict:
    key = os.environ["P17_API_KEY"]
    headers = {"X-API-Key": key}
    limits = httpx.Limits(max_connections=args.concurrency, max_keepalive_connections=args.concurrency)
    async with httpx.AsyncClient(base_url=args.base, headers=headers, timeout=10, limits=limits) as client:
        session = (await client.get("/api/v1/session")).json()
        run_id = datetime.now(UTC).strftime("%H%M%S%f")
        semaphore = asyncio.Semaphore(args.concurrency)
        write_times: list[float] = []
        recall_times: list[float] = []
        errors = {"write": 0, "recall": 0}

        async def write(index: int) -> None:
            body = {
                "tenant_id": session["tenant_id"], "caller_id": session["caller_id"],
                "purpose": "Latency benchmark fact", "scope": "team", "fact_key": None,
                "content": f"Benchmark {run_id} fact {index}: team member {index % 17} accrues {index % 5 + 1} benchmark units per cycle.",
                "confidence": 0.5,
            }
            async with semaphore:
                started = time.perf_counter()
                response = await client.post("/api/v1/memories", json=body,
                                             headers={"Idempotency-Key": f"bench-{run_id}-{index}"})
                elapsed = time.perf_counter() - started
            if response.status_code in (200, 201):
                write_times.append(elapsed)
            else:
                errors["write"] += 1

        async def recall(index: int) -> None:
            body = {"query": QUESTIONS[index % len(QUESTIONS)], "top_k": 3}
            async with semaphore:
                started = time.perf_counter()
                response = await client.post("/api/v1/recall", json=body)
                elapsed = time.perf_counter() - started
            if response.status_code == 200:
                recall_times.append(elapsed)
            else:
                errors["recall"] += 1

        write_started = time.perf_counter()
        await asyncio.gather(*(write(i) for i in range(args.writes)))
        write_wall = time.perf_counter() - write_started
        recall_started = time.perf_counter()
        await asyncio.gather(*(recall(i) for i in range(args.recalls)))
        recall_wall = time.perf_counter() - recall_started

    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "environment": {
            "api": "uvicorn, one worker, native on the developer laptop",
            "database": "PostgreSQL 18 with pgvector 0.8, native, single instance",
            "provider": session["provider"],
            "embedding_model": session["embedding_model"],
            "embedding_dimension": session["embedding_dimension"],
            "policy_version": session["policy_version"],
        },
        "workload": {
            "writes": args.writes, "recalls": args.recalls, "concurrency": args.concurrency,
            "write_mix": "unique content, team scope, one Idempotency-Key per write",
            "recall_mix": "five rotating questions, top_k=3, both scopes",
        },
        "results": [
            summarise("write", write_times, errors["write"], write_wall),
            summarise("recall", recall_times, errors["recall"], recall_wall),
        ],
        "notes": "Fixture embeddings: latency excludes Azure calls. Not a capacity claim for production.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://127.0.0.1:8217")
    parser.add_argument("--writes", type=int, default=200)
    parser.add_argument("--recalls", type=int, default=300)
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument("--out", default="eval/results.json")
    args = parser.parse_args()
    report = asyncio.run(run(args))
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    for row in report["results"]:
        print(json.dumps(row))


if __name__ == "__main__":
    main()
