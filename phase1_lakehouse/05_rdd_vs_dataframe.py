import csv
import os
import statistics
import sys
import time

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

os.environ["PYSPARK_PYTHON"] = sys.executable
CSV_FILE = "consumer_electronics_sales_data.csv"

spark = (SparkSession.builder.appName("GlobalMart task 1.3").master("local[2]")
         .config("spark.driver.host", "127.0.0.1")
         .config("spark.driver.bindAddress", "127.0.0.1")
         .config("spark.sql.shuffle.partitions", "4")
         .getOrCreate())
sc = spark.sparkContext
sc.setLogLevel("ERROR")

# 1. RDD version: we spell out every step ourselves
lines = sc.textFile(CSV_FILE, 2)
header = lines.first()
names = header.split(",")
CATEGORY = names.index("ProductCategory")
BRAND = names.index("ProductBrand")
SATISFACTION = names.index("CustomerSatisfaction")


def build_rdd():
    return (lines.filter(lambda line: line != header)
            .map(lambda line: next(csv.reader([line])))
            .filter(lambda row: int(row[SATISFACTION]) <= 2)
            .map(lambda row: ((row[CATEGORY], row[BRAND]), 1))
            .reduceByKey(lambda a, b: a + b, 4))


# 2. DataFrame version: we say what we want and Catalyst plans the steps
def build_df():
    return (spark.read.option("header", "true").csv(CSV_FILE)
            .filter(F.col("CustomerSatisfaction").cast("int") <= 2)
            .groupBy("ProductCategory", "ProductBrand").count())


# 3. Run both and check that they agree
sc.setJobDescription("RDD version")
rdd = build_rdd()
rdd_result = dict(rdd.collect())
sc.setJobDescription("DataFrame version")
df = build_df()
df_result = {(r[0], r[1]): r[2] for r in df.collect()}

print("Groups:", len(df_result), "| Low-satisfaction rows:", sum(df_result.values()))
print("Same answer from both:", rdd_result == df_result)
for key, count in sorted(df_result.items(), key=lambda kv: (-kv[1], kv[0]))[:5]:
    print("  ", key, count)


# 4. Time each one five more times and take the middle value
def median_ms(build, label):
    sc.setJobDescription(label)
    times = []
    for _ in range(5):
        start = time.perf_counter()
        build().collect()
        times.append((time.perf_counter() - start) * 1000)
    return statistics.median(times)


print(f"RDD median:       {median_ms(build_rdd, 'RDD timing'):.0f} ms")
print(f"DataFrame median: {median_ms(build_df, 'DataFrame timing'):.0f} ms")

# 5. Show how Spark ran each one
print("\n===== RDD LINEAGE =====")
print(rdd.toDebugString().decode())
print("\n===== DATAFRAME PLANS =====")
df.explain(extended=True)

input("\nSpark UI is open at " + sc.uiWebUrl + " - press Enter here to finish. ")
spark.stop()
