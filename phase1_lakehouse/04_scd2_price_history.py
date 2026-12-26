# Databricks notebook source
from delta.tables import DeltaTable
from pyspark.sql import functions as F

silver_path = "abfss://silver@globalmartdheena01.dfs.core.windows.net/electronics_sales"
dim_path = "abfss://gold@globalmartdheena01.dfs.core.windows.net/dim_product_state"

SEED = 42
FIRST_LOAD = "2026-01-01T00:00:00Z"
CHANGE_TIME = "2026-04-01T00:00:00Z"

silver = spark.read.format("delta").load(silver_path)

# 1. First version of every product, using the original Kaggle prices
first = silver.select(
    "product_id", "scd_value",
    F.lit(FIRST_LOAD).cast("timestamp").alias("valid_from"),
    F.lit(None).cast("timestamp").alias("valid_to"),
    F.lit(True).alias("is_current"),
    F.lit("kaggle_original").alias("value_origin"))
first.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(dim_path)

# 2. A made-up batch of 500 products: 450 new prices and 50 unchanged ones
picked = (silver.select("product_id", "scd_value")
    .withColumn("sort_key", F.xxhash64("product_id", F.lit(SEED)))
    .orderBy("sort_key", "product_id").limit(500))
ranked = picked.selectExpr("product_id", "scd_value",
    "row_number() OVER (ORDER BY sort_key, product_id) AS change_no")
batch = ranked.select(
    "change_no", "product_id",
    F.when(F.col("change_no") > 450, F.col("scd_value"))
     .when(F.col("change_no") % 2 == 0, F.round(F.col("scd_value") * 1.10, 2))
     .otherwise(F.round(F.col("scd_value") * 0.90, 2)).alias("scd_value"),
    F.lit(CHANGE_TIME).cast("timestamp").alias("change_time"))

# 3. Close the old version and add the new one in a single MERGE
def apply_changes(batch):
    dim = DeltaTable.forPath(spark, dim_path)
    current = (dim.toDF().filter("is_current")
               .select("product_id", F.col("scd_value").alias("old_value")))
    changed = (batch.join(current, "product_id", "left")
               .filter("old_value IS NULL OR scd_value <> old_value").drop("old_value"))
    to_close = changed.withColumn("merge_key", F.col("product_id"))
    to_insert = changed.withColumn("merge_key", F.lit(None).cast("string"))

    (dim.alias("t")
        .merge(to_close.unionByName(to_insert).alias("s"),
               "t.product_id = s.merge_key AND t.is_current = true")
        .whenMatchedUpdate(set={"is_current": "false", "valid_to": "s.change_time"})
        .whenNotMatchedInsert(
            condition="s.merge_key IS NULL",
            values={"product_id": "s.product_id", "scd_value": "s.scd_value",
                    "valid_from": "s.change_time", "valid_to": "NULL",
                    "is_current": "true", "value_origin": "'synthetic_change'"})
        .execute())

def show_counts(label):
    d = spark.read.format("delta").load(dim_path)
    print(label, "| total:", d.count(), "| current:", d.filter("is_current").count(),
          "| closed:", d.filter("NOT is_current").count())

# 4. Run it, showing the same three products before and after
sample = [r.product_id for r in batch.orderBy("change_no").limit(3).collect()]
def show_sample():
    display(spark.read.format("delta").load(dim_path)
            .filter(F.col("product_id").isin(sample)).orderBy("product_id", "valid_from"))

show_counts("Before merge ")
show_sample()
apply_changes(batch)
show_counts("After merge  ")
show_sample()

# 5. Run the same batch again: nothing should change
apply_changes(batch)
show_counts("After re-run ")

# 6. No product may have more than one current version
d = spark.read.format("delta").load(dim_path)
print("Products with more than one current row:",
      d.filter("is_current").groupBy("product_id").count().filter("count > 1").count())
display(DeltaTable.forPath(spark, dim_path).history().select("version", "timestamp", "operation"))

# COMMAND ----------

