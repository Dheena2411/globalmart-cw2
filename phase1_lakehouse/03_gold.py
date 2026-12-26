# Databricks notebook source
from pyspark.sql import functions as F

silver_path = "abfss://silver@globalmartdheena01.dfs.core.windows.net/electronics_sales"
gold_base = "abfss://gold@globalmartdheena01.dfs.core.windows.net"

silver = spark.read.format("delta").load(silver_path)

metrics = [
    F.count("*").alias("record_count"),
    F.avg("primary_metric").alias("avg_primary_metric"),      # price, currency as published
    F.avg("secondary_metric").alias("avg_secondary_metric"),  # satisfaction, 1 to 5
    F.avg("target_label").alias("positive_target_rate"),      # share with purchase intent, 0 to 1
]

# 1. The table the brief asks for: one row per category and product
product_gold = silver.groupBy("category", "product_id").agg(*metrics)
product_gold.write.format("delta").mode("overwrite").save(f"{gold_base}/product_metrics")

# 2. An extra summary: one row per category
category_gold = silver.groupBy("category").agg(*metrics)
category_gold.write.format("delta").mode("overwrite").save(f"{gold_base}/category_metrics")

# 3. Check them
print("Product rows:", spark.read.format("delta").load(f"{gold_base}/product_metrics").count())
display(spark.read.format("delta").load(f"{gold_base}/product_metrics").limit(5))
display(spark.read.format("delta").load(f"{gold_base}/category_metrics").orderBy("category"))

# COMMAND ----------

