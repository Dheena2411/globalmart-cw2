"""Task 4.1: split the original Kaggle data into training and test files for AutoML."""
import csv
import random
import sys
from collections import Counter

INPUT_FILE = sys.argv[1] if len(sys.argv) > 1 else "consumer_electronics_sales_data.csv"
SEED = 42
TEST_SHARE = 0.2
TARGET = "PurchaseIntent"
# ProductID is left out on purpose: it is only a row identifier
FEATURES = ["ProductCategory", "ProductBrand", "ProductPrice", "CustomerAge",
            "CustomerGender", "PurchaseFrequency", "CustomerSatisfaction"]


def split_rows(rows):
    """Put 20% of each class in the test set, so both files keep the same yes/no balance."""
    rng = random.Random(SEED)
    train, test = [], []
    for label in ("0", "1"):
        group = [r for r in rows if r[TARGET] == label]
        rng.shuffle(group)
        cut = round(len(group) * TEST_SHARE)
        test += group[:cut]
        train += group[cut:]
    rng.shuffle(train)
    rng.shuffle(test)
    return train, test


def save(rows, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FEATURES + [TARGET], extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main():
    with open(INPUT_FILE, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    train, test = split_rows(rows)
    save(train, "ml_train.csv")
    save(test, "ml_test.csv")

    for name, part in (("All", rows), ("Train", train), ("Test", test)):
        counts = Counter(r[TARGET] for r in part)
        print(f"{name:<6} rows: {len(part):>5} | no (0): {counts['0']:>5} | "
              f"yes (1): {counts['1']:>5} | yes share: {counts['1'] / len(part):.1%}")
    shared = {r["ProductID"] for r in train} & {r["ProductID"] for r in test}
    print(f"Unique products: {len({r['ProductID'] for r in rows})} | in both files: {len(shared)}")


if __name__ == "__main__":
    main()
