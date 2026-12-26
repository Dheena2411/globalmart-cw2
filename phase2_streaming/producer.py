"""Send SIMULATED shopping events, built from the Kaggle electronics data, to Azure Event Hubs.

These events are not a real clickstream. The product, category and satisfaction come from
Kaggle. The event type, latency and time are generated here with a fixed seed.
"""
import argparse
import asyncio
import csv
import json
import os
import random
import signal
import sys
import uuid
from datetime import datetime, timedelta, timezone

from azure.eventhub import EventData
from azure.eventhub.aio import EventHubProducerClient
from azure.eventhub.exceptions import AuthenticationError, EventHubError

SEED = 42
CSV_FILE = "consumer_electronics_sales_data.csv"
FAILED_FILE = "failed_events.jsonl"
MAX_FAILED_BATCHES = 3
EVENT_TYPES = ["view", "cart", "purchase"]
# Chance of each event type, depending on the product's PurchaseIntent
WEIGHTS = {"1": [60, 25, 15], "0": [80, 15, 5]}


def load_products(path=CSV_FILE):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def make_event(products, rng, number, start, rate):
    """Build one event with exactly the seven fields in the brief."""
    row = rng.choice(products)
    latency = min(3000, round(rng.lognormvariate(5, 0.6)))
    when = start + timedelta(seconds=number / rate)
    return {
        "event_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"globalmart/{SEED}/{number}")),
        "product_id": row["ProductID"],
        "category": row["ProductCategory"],
        "event_type": rng.choices(EVENT_TYPES, WEIGHTS[row["PurchaseIntent"]])[0],
        "metric_value": (int(row["CustomerSatisfaction"]) - 3) / 2,
        "latency_ms": latency,
        "event_timestamp": when.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
    }


async def send(client, events):
    """Send one batch. The SDK retries short network problems before raising an error."""
    batch = await client.create_batch()
    for event in events:
        message = EventData(json.dumps(event))
        message.content_type = "application/json"
        message.properties = {"origin": "simulated", "seed": str(SEED)}
        batch.add(message)
    await client.send_batch(batch)


async def run(client, products, rate, seconds, stop):
    rng = random.Random(SEED)
    start = datetime.now(timezone.utc)
    clock = asyncio.get_running_loop().time
    clock_start = clock()
    sent = failed = failed_in_a_row = 0
    print(f"Replay start: {start.isoformat()} | seed {SEED} | {rate} events/sec | SIMULATED")

    for second in range(seconds):
        # Wait until this second is over, or stop early if Ctrl+C is pressed
        try:
            await asyncio.wait_for(stop.wait(), max(0, clock_start + second + 1 - clock()))
        except asyncio.TimeoutError:
            pass
        if stop.is_set():
            print("Stopping early.")
            break

        first = second * rate
        events = [make_event(products, rng, n, start, rate) for n in range(first, first + rate)]
        try:
            await send(client, events)
            sent += len(events)
            failed_in_a_row = 0
        except AuthenticationError:
            print("Azure refused the connection string. Check that you copied all of it.")
            failed += len(events)
            break
        except EventHubError as error:
            failed += len(events)
            failed_in_a_row += 1
            with open(FAILED_FILE, "a", encoding="utf-8") as f:
                f.writelines(json.dumps(e) + "\n" for e in events)
            print(f"Batch failed ({type(error).__name__}). Saved to {FAILED_FILE}.")
            if failed_in_a_row >= MAX_FAILED_BATCHES:
                print("Too many failures in a row, so stopping.")
                break
        if (second + 1) % 10 == 0:
            print(f"{second + 1:>4}s | sent {sent} | failed {failed}")

    print(f"Finished. Sent: {sent} | Failed: {failed}")
    return sent, failed


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rate", type=int, default=10, choices=range(5, 21), metavar="5-20")
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--dry-run", action="store_true", help="print 5 events, send nothing")
    args = parser.parse_args()
    products = load_products()

    if args.dry_run:
        rng = random.Random(SEED)
        now = datetime.now(timezone.utc)
        for n in range(5):
            print(json.dumps(make_event(products, rng, n, now, args.rate)))
        return

    connection = os.environ.get("EVENTHUB_CONNECTION_STRING")
    if not connection:
        sys.exit("Set EVENTHUB_CONNECTION_STRING first.")

    stop = asyncio.Event()
    if sys.platform != "win32":
        for sig in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(sig, stop.set)

    # "async with" always closes the connection, even after an error or Ctrl+C
    async with EventHubProducerClient.from_connection_string(connection) as client:
        await run(client, products, args.rate, args.seconds, stop)


if __name__ == "__main__":
    asyncio.run(main())
