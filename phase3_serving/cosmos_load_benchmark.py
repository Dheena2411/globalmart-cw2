"""Task 3.1: load 1,000 products into Cosmos DB and measure the cost of three kinds of read."""
import csv
import hashlib
import os
import statistics
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from azure.cosmos import CosmosClient, PartitionKey

INPUT_FILE = "silver_clean.csv"
RESULT_FILE = "ru_benchmark.csv"
DATABASE = "globalmart"
CONTAINER = "products"
PER_CATEGORY = 200  # 5 categories x 200 = 1,000 documents
REPEATS = 5


def choose_documents(rows, per_category=PER_CATEGORY):
    """Pick the same products every time: 200 per category, ordered by a hash of the ID."""
    ordered = sorted(rows, key=lambda r: hashlib.sha256(r["product_id"].encode()).hexdigest())
    taken, documents = Counter(), []
    for row in ordered:
        if taken[row["category"]] < per_category:
            taken[row["category"]] += 1
            documents.append({
                "id": row["record_id"],
                "product_id": row["product_id"],
                "category": row["category"],
                "brand": row["ProductBrand"],
                "primary_metric": float(row["primary_metric"]),
                "secondary_metric": float(row["secondary_metric"]),
                "target_label": int(row["target_label"]),
            })
    return documents


def show_key_choice(rows):
    """Compare the two possible partition keys on all the Silver rows."""
    print("\nPartition key comparison (all Silver rows)")
    for key in ("product_id", "category"):
        counts = Counter(r[key] for r in rows)
        largest = max(counts.values())
        print(f"  /{key:<11} distinct values: {len(counts):>5} | largest holds "
              f"{largest} rows ({largest / len(rows):.2%})")


def charge(container):
    """The Request Units that Cosmos DB reported for the last call."""
    return float(container.client_connection.last_response_headers["x-ms-request-charge"])


def run_query(container, query, parameters, **options):
    """Run a query, adding up the charge of every page of results."""
    total, count = 0.0, 0
    pages = container.query_items(query=query, parameters=parameters, **options).by_page()
    for page in pages:
        count += len(list(page))
        total += charge(container)
    return total, count


def benchmark(container, sample):
    product = [{"name": "@id", "value": sample["product_id"]}]
    low = [{"name": "@max", "value": 2}]

    def point_read():
        container.read_item(item=sample["id"], partition_key=sample["product_id"])
        return charge(container), 1

    def one_partition():
        return run_query(
            container,
            "SELECT c.category, c.primary_metric FROM c WHERE c.product_id = @id",
            product, partition_key=sample["product_id"])

    def all_partitions():
        return run_query(
            container,
            "SELECT c.product_id, c.secondary_metric FROM c WHERE c.secondary_metric <= @max",
            low, enable_cross_partition_query=True)

    results = []
    for name, test in (("a) point read", point_read),
                       ("b) single-partition query", one_partition),
                       ("c) cross-partition query", all_partitions)):
        charges, times = [], []
        for _ in range(REPEATS):
            start = time.perf_counter()
            request_units, documents = test()
            times.append((time.perf_counter() - start) * 1000)
            charges.append(request_units)
        results.append((name, documents, round(statistics.median(charges), 2),
                        round(statistics.median(times))))
    return results


def main():
    endpoint, key = os.environ.get("COSMOS_ENDPOINT"), os.environ.get("COSMOS_KEY")
    if not endpoint or not key:
        sys.exit("Set COSMOS_ENDPOINT and COSMOS_KEY first.")
    with open(INPUT_FILE, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    show_key_choice(rows)
    documents = choose_documents(rows)

    client = CosmosClient(endpoint, credential=key)
    database = client.create_database_if_not_exists(DATABASE)
    container = database.create_container_if_not_exists(
        id=CONTAINER, partition_key=PartitionKey(path="/product_id"))

    # Upsert means "add it, or replace it if it is already there", so re-running is safe
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=10) as pool:
        saved = len(list(pool.map(container.upsert_item, documents)))
    print(f"\nUpserted {saved} documents in {time.perf_counter() - start:.1f} s")
    stored = list(container.query_items("SELECT VALUE COUNT(1) FROM c",
                                        enable_cross_partition_query=True))[0]
    print(f"Documents in the container: {stored}")

    results = benchmark(container, documents[0])
    print(f"\n{'Read':<28}{'Documents':>10}{'RU':>10}{'Time (ms)':>12}")
    for name, count, request_units, milliseconds in results:
        print(f"{name:<28}{count:>10}{request_units:>10.2f}{milliseconds:>12}")
    with open(RESULT_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["read", "documents", "median_request_units", "median_ms"])
        writer.writerows(results)
    print(f"\nSaved to {RESULT_FILE}. Medians of {REPEATS} runs each.")


if __name__ == "__main__":
    main()
