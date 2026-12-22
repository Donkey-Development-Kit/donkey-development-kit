"""Nightly batch: enrich records against a windowed token budget, unattended.

The loop paces every request against the budget before it is sent, so the request that
would cross the reserve is never issued and no 429 is taken. When the window is spent it
waits for the reset and carries on. Each batch is checkpointed only after it succeeds, so a
rerun resumes where the last one stopped instead of starting again from record zero.

Run against the simulator (see README.md):  python enrich.py --count 60 --out enriched.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI

from donkey_kit import BudgetReserveReached, Donkey

MODEL = "gpt-5.1"
BATCH = 20  # records per checkpoint; pacing itself is per request
RESERVE = 0.05  # keep 5% of the window in hand; never spend the request that earns a 429


def records(count: int) -> list[dict[str, Any]]:
    """Synthetic product records. A real job reads them from its own source."""
    return [{"id": f"sku-{n:06d}", "name": f"Widget {n}"} for n in range(count)]


def done_ids(out: Path) -> set[str]:
    """Ids already checkpointed by an earlier run."""
    if not out.exists():
        return set()
    return {json.loads(line)["id"] for line in out.read_text().splitlines() if line}


def checkpoint(out: Path, batch: Sequence[dict[str, Any]]) -> None:
    """Append one finished batch. Called only after every record in it succeeded."""
    with out.open("a") as fh:
        for row in batch:
            fh.write(json.dumps(row) + "\n")


async def enrich_one(donkey: Donkey, client: AsyncOpenAI, record: dict[str, Any]) -> dict[str, Any]:
    """One paced model call. Pacing wraps the request, so it refuses before the call."""
    async with donkey.budget.pace(reserve=RESERVE):
        reply = await client.responses.create(
            model=MODEL, input=f"Describe {record['name']} in one line.", max_output_tokens=16
        )
    return {"id": record["id"], "description": reply.output_text}


async def enrich_all(donkey: Donkey, todo: list[dict[str, Any]], out: Path) -> int:
    """Enrich everything in ``todo``; return how many times the loop waited for a reset."""
    client = donkey.openai(sync=False)
    waits = 0
    for start in range(0, len(todo), BATCH):
        batch = todo[start : start + BATCH]
        rows: list[dict[str, Any]] = []
        for record in batch:
            while True:
                try:
                    rows.append(await enrich_one(donkey, client, record))
                    break
                except BudgetReserveReached as exc:
                    if exc.reset_at is None:
                        raise  # waiting cannot make progress without a reset time
                    waits += 1
                    await donkey.budget.wait_for_reset(window=exc.window)
        checkpoint(out, rows)  # only advance once the batch is complete
    return waits


async def main(count: int, out: Path) -> None:
    todo = [r for r in records(count) if r["id"] not in done_ids(out)]
    async with Donkey.from_env() as donkey:
        waits = await enrich_all(donkey, todo, out)
    print(f"enriched {len(todo)} records, waited for the budget window {waits} time(s)")


def cli() -> None:
    parser = argparse.ArgumentParser(description="Enrich records against a windowed token budget.")
    # 600 records need about 40,000 tokens, two 20,000-token windows, so the loop waits twice.
    parser.add_argument("--count", type=int, default=600, help="records to enrich")
    parser.add_argument("--out", type=Path, default=Path("enriched.jsonl"), help="checkpoint file")
    args = parser.parse_args()
    asyncio.run(main(args.count, args.out))


if __name__ == "__main__":
    cli()
