#!/usr/bin/env python3
"""Network-free simulation of sequential vs bounded-parallel quote downloads."""
from __future__ import annotations

import argparse
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor


def run_sequential(tickers: int, latency_seconds: float) -> float:
    started = time.perf_counter()
    for _ in range(tickers):
        time.sleep(latency_seconds)
    return time.perf_counter() - started


def run_bounded_parallel(tickers: int, latency_seconds: float, workers: int) -> float:
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as executor:
        list(executor.map(lambda _: time.sleep(latency_seconds), range(tickers)))
    return time.perf_counter() - started


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tickers", type=int, default=25)
    parser.add_argument("--latency-ms", type=float, default=400.0)
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    tickers = max(1, args.tickers)
    latency = max(0.001, args.latency_ms / 1000.0)
    workers = min(tickers, min(6, max(4, args.workers)))
    before = run_sequential(tickers, latency)
    after = run_bounded_parallel(tickers, latency, workers)
    result = {
        "type": "SIMULACAO_SEM_REDE",
        "tickers": tickers,
        "latency_per_ticker_assumed_ms": args.latency_ms,
        "bounded_workers": workers,
        "before_sequential_seconds_measured_in_simulation": round(before, 3),
        "after_bounded_parallel_seconds_measured_in_simulation": round(after, 3),
        "speedup_simulated": round(before / after, 2) if after else None,
        "target_under_10_seconds_met_in_simulation": after < 10.0,
        "formula_expected_before_seconds": round(tickers * latency, 3),
        "formula_expected_after_seconds": round(math.ceil(tickers / workers) * latency, 3),
        "note": "Sleep simulation only; not a real Yahoo/API/ZimaOS measurement.",
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
