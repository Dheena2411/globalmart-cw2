# Databricks notebook source
from pyspark.sql.functions import col, current_timestamp, lit

base = "abfss://bronze@globalmartdheena01.dfs.core.windows.net"

# 1. Read the original CSV, keeping every value as text
raw = spark.read.option("header", "true").csv(f"{base}/raw/consumer_electronics_sales_data.csv")

# 2. Add where the data came from and when it was loaded
bronze = (raw
    .withColumn("ingest_timestamp", current_timestamp())
    .withColumn("source_file", col("_metadata.file_path"))
    .withColumn("source_publisher", lit("rabieelkharoua"))
    .withColumn("source_url", lit("https://www.kaggle.com/datasets/rabieelkharoua/consumer-electronics-sales-dataset")))

# 3. Save it as a Delta table
bronze.write.format("delta").mode("overwrite").save(f"{base}/electronics_sales")

# 4. Check it
check = spark.read.format("delta").load(f"{base}/electronics_sales")
print(check.count())
display(check.limit(5))

# COMMAND ----------

