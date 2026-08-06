"""Simple load test: many simulated nodes posting readings concurrently.

Usage:
    python scripts/loadtest.py --base http://localhost:8000 --key vbk_... \
        --nodes 50 --batches 20

Every virtual node uses the same device key (fine for load, not for data
quality). Reports throughput and latency percentiles.
"""

import argparse
import asyncio
import random
import statistics
import time

import httpx

PARAMS = {"ph": (5.5, 6.5), "ec": (800, 1400), "water_temp": (18, 24),
          "air_temp": (20, 30), "humidity": (50, 75)}


def batch(size: int) -> dict:
    readings = []
    for _ in range(size):
        p, (lo, hi) = random.choice(list(PARAMS.items()))
        readings.append({"parameter": p, "value": round(random.uniform(lo, hi), 2)})
    return {"readings": readings}


async def node(client, url, key, batches, size, latencies, errors):
    for _ in range(batches):
        start = time.perf_counter()
        try:
            res = await client.post(url, json=batch(size), headers={"X-Device-Key": key})
            if res.status_code != 200:
                errors.append(res.status_code)
        except httpx.HTTPError as e:
            errors.append(type(e).__name__)
        latencies.append((time.perf_counter() - start) * 1000)


async def main(args):
    url = args.base.rstrip("/") + "/api/v1/ingest"
    latencies, errors = [], []
    started = time.perf_counter()
    async with httpx.AsyncClient(timeout=30) as client:
        await asyncio.gather(*(node(client, url, args.key, args.batches, args.size,
                                    latencies, errors) for _ in range(args.nodes)))
    elapsed = time.perf_counter() - started
    total = len(latencies)
    q = statistics.quantiles(latencies, n=100)
    print(f"{total} requests in {elapsed:.1f}s = {total / elapsed:.1f} req/s, "
          f"{total * args.size / elapsed:.0f} readings/s")
    print(f"latency ms: p50={q[49]:.0f} p95={q[94]:.0f} p99={q[98]:.0f}")
    print(f"errors: {len(errors)} {sorted(set(map(str, errors)))}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--key", required=True)
    ap.add_argument("--nodes", type=int, default=20)
    ap.add_argument("--batches", type=int, default=10)
    ap.add_argument("--size", type=int, default=7)
    asyncio.run(main(ap.parse_args()))
