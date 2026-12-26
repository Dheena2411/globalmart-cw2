# Databricks notebook source
from pyspark.sql import functions as F

bronze_path = "abfss://bronze@globalmartdheena01.dfs.core.windows.net/electronics_sales"
silver_path = "abfss://silver@globalmartdheena01.dfs.core.windows.net/electronics_sales"
rejects_path = "abfss://silver@globalmartdheena01.dfs.core.windows.net/electronics_sales_rejects"

SEED = 42
START = 1767225600   # 2026-01-01 00:00 UTC, in seconds
DAYS = 90

bronze = spark.read.format("delta").load(bronze_path)

# 1. Convert text to proper types (a bad value becomes null instead of crashing)
types = {"ProductPrice": "double", "CustomerAge": "int", "CustomerGender": "int",
         "PurchaseFrequency": "int", "CustomerSatisfaction": "int", "PurchaseIntent": "int"}
typed = bronze
for name, t in types.items():
    typed = typed.withColumn(name, F.expr(f"try_cast({name} AS {t})"))

# 2. Add the standard columns from Table 3 of the brief
mapped = (typed
    .withColumn("product_id", F.trim("ProductID"))
    .withColumn("record_id", F.concat(F.lit("ODD-"), F.col("product_id")))
    .withColumn("category", F.col("ProductCategory"))
    .withColumn("primary_metric", F.col("ProductPrice"))
    .withColumn("secondary_metric", F.col("CustomerSatisfaction").cast("double"))
    .withColumn("target_label", F.col("PurchaseIntent"))
    .withColumn("event_timestamp", F.timestamp_seconds(
        F.lit(START) + F.pmod(F.xxhash64("product_id", F.lit(SEED)), F.lit(DAYS * 86400))))
    .withColumn("event_timestamp_is_synthetic", F.lit(True))
    .withColumn("summary_context", F.format_string(
        "%s %s priced at %.2f with a customer satisfaction score of %d out of 5.",
        "ProductBrand", "ProductCategory", "ProductPrice", "CustomerSatisfaction"))
    .withColumn("scd_value", F.col("ProductPrice")))

# 3. Separate the bad rows from the good ones
is_valid = F.coalesce(F.col("product_id").rlike("^[0-9]+$"), F.lit(False))
silver = mapped.filter(is_valid)
rejects = mapped.filter(~is_valid)

# 4. Save, with one folder per category
(silver.write.format("delta").mode("overwrite").option("overwriteSchema", "true")
    .partitionBy("category").save(silver_path))
rejects.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(rejects_path)

# 5. Check it
s = spark.read.format("delta").load(silver_path)
print("Bronze rows:    ", bronze.count())
print("Silver rows:    ", s.count())
print("Unique IDs:     ", s.select("record_id").distinct().count())
print("Rejected rows:  ", spark.read.format("delta").load(rejects_path).count())
print("Failed casts:   ", s.filter(" OR ".join(f"{c} IS NULL" for c in types)).count())
display(s.select("record_id", "product_id", "category", "primary_metric", "secondary_metric",
                 "target_label", "event_timestamp", "summary_context", "scd_value").limit(5))

# COMMAND ----------

