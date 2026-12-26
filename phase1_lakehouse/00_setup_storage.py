# Databricks notebook source
# MAGIC %sql
# MAGIC CREATE EXTERNAL LOCATION IF NOT EXISTS globalmart_bronze
# MAGIC URL 'abfss://bronze@globalmartdheena01.dfs.core.windows.net/'
# MAGIC WITH (STORAGE CREDENTIAL globalmart_credential);
# MAGIC
# MAGIC CREATE EXTERNAL LOCATION IF NOT EXISTS globalmart_silver
# MAGIC URL 'abfss://silver@globalmartdheena01.dfs.core.windows.net/'
# MAGIC WITH (STORAGE CREDENTIAL globalmart_credential);
# MAGIC
# MAGIC CREATE EXTERNAL LOCATION IF NOT EXISTS globalmart_gold
# MAGIC URL 'abfss://gold@globalmartdheena01.dfs.core.windows.net/'
# MAGIC WITH (STORAGE CREDENTIAL globalmart_credential);

# COMMAND ----------

display(dbutils.fs.ls("abfss://bronze@globalmartdheena01.dfs.core.windows.net/raw/"))

# COMMAND ----------

# MAGIC %sql SHOW EXTERNAL LOCATIONS

# COMMAND ----------

