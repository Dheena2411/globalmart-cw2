# Databricks notebook source
from pyspark.sql import functions as F

silver_path = "abfss://silver@globalmartdheena01.dfs.core.windows.net/electronics_sales"
export_path = "abfss://gold@globalmartdheena01.dfs.core.windows.net/exports/silver_clean"

out = (spark.read.format("delta").load(silver_path)
    .select("record_id", "product_id", "category", "primary_metric", "secondary_metric",
            "target_label",
            F.date_format("event_timestamp", "yyyy-MM-dd'T'HH:mm:ss'Z'").alias("event_timestamp"),
            "summary_context", "ProductBrand", "CustomerAge", "CustomerGender", "PurchaseFrequency")
    .orderBy(F.col("product_id").cast("int")))

out.coalesce(1).write.mode("overwrite").option("header", "true").csv(export_path)
print("Exported rows:", spark.read.option("header", "true").csv(export_path).count())
display(dbutils.fs.ls(export_path))

# COMMAND ----------

