# GlobalMart Omnichannel Intelligence Platform

6DATA006W.1 Big Data Analytics, Coursework 2. An Azure data pipeline that stores and cleans product data, processes simulated live events, serves the results on a dashboard, and adds machine learning and a safety-checked AI summary.

| | |
|---|---|
| **Student ID** | W2120537 |
| **Last digit (D0)** | 7 |
| **Track** | ODD: Consumer Electronics Sales |
| **Video demo** | https://youtu.be/NdFi5aaqr40 |

## 1. Dataset

| | |
|---|---|
| **Name** | Predict Consumer Electronics Sales Dataset |
| **Link** | https://www.kaggle.com/datasets/rabieelkharoua/consumer-electronics-sales-dataset |
| **Publisher** | rabieelkharoua (Rabie El Kharoua) |
| **Licence** | CC BY 4.0 (Attribution 4.0 International) |
| **Date accessed** | 25/12/2026 |
| **File** | `consumer_electronics_sales_data.csv` (478,367 bytes) |
| **Size** | 9,000 rows, 9 columns, 9,000 unique products |
| **Target** | `PurchaseIntent`: 5,098 yes (56.6%), 3,902 no (43.4%) |
| **Nature** | Synthetic: the publisher says it was generated for educational purposes |

Original columns: `ProductID`, `ProductCategory`, `ProductBrand`, `ProductPrice`, `CustomerAge`, `CustomerGender`, `PurchaseFrequency`, `CustomerSatisfaction`, `PurchaseIntent`.

The unedited file is in `data/raw/`. To download it again:

1. Create a free Kaggle account and complete the setup in section 5.
2. Run these commands from the main folder:

```bash
kaggle auth login
kaggle datasets download -d rabieelkharoua/consumer-electronics-sales-dataset -p data/raw --unzip
shasum -a 256 data/raw/consumer_electronics_sales_data.csv
```

The last command prints the file's fingerprint. It should be:
`0dae140074c01ed65de238de5214298f3fe15c3ea88d149f3f0a6242625f377e`

## 2. How it works

```mermaid
flowchart LR
    CSV["Kaggle CSV"] --> B["Bronze: raw copy"] --> S["Silver: cleaned"] --> G["Gold: summaries and price history"]
    CSV --> P["producer.py: simulated events"] --> EH["Event Hubs"] --> SA["Stream Analytics: 10-second windows"] --> F["Azure Function: alerts"]
    S --> C["Cosmos DB"] --> D["Streamlit dashboard"]
    S --> K["Azure Data Explorer: KQL"]
    CSV --> M["Azure ML: AutoML"]
    S --> L["gpt-4.1-mini: checked summary"] --> CS["Content Safety"]
```

| Folder | What is in it |
|---|---|
| `data/raw/` | Original Kaggle file |
| `phase1_lakehouse/` | Bronze, Silver, Gold and price history notebooks, Spark comparison, CSV export |
| `phase2_streaming/` | Event producer, Stream Analytics query, alert function and its setup script |
| `phase3_serving/` | Cosmos DB load and cost test, KQL queries, dashboard |
| `phase4_mlops/` | Training and test split, LLM summary, safety check, unit tests |
| `.github/workflows/` | `evaluate.yml`, which checks the code on every push |

## 3. From raw to Silver

This mapping is done in `phase1_lakehouse/02_silver.py`. All original columns are kept next to the new ones.

| Silver column | Comes from | Type of data |
|---|---|---|
| `record_id` | `"ODD-"` + `ProductID` | Derived |
| `product_id` | `ProductID` as text | Original value |
| `category` | `ProductCategory` | Original value |
| `primary_metric` | `ProductPrice` ($, from the Kaggle page) | Original value |
| `secondary_metric` | `CustomerSatisfaction` (1 to 5) | Original value |
| `target_label` | `PurchaseIntent` (0 or 1) | Original value |
| `scd_value` | `ProductPrice` | Original value |
| `summary_context` | Sentence built from brand, category, price and satisfaction | **Generated text** |
| `event_timestamp` | Date and time within 90 days from 1 January 2026 | **Synthetic** |

- Rows with an empty or non-numeric `product_id` go to a separate rejects table. There were 0.
- Each `ProductID` appears once, so it is the unique key and no duplicates had to be removed.
- Bronze also records the load time, source file, publisher and link.

## 4. What is not original Kaggle data

The dataset has no dates, reviews, price changes or live events, so these were generated. The random choices use seed 42.

| Generated data | How it was made |
|---|---|
| `event_timestamp` | Calculated from a hash of the product ID and the seed, so it is the same every run. A column called `event_timestamp_is_synthetic` marks it. |
| `summary_context` | A fixed sentence template filled with original values. It is not a customer review. |
| Price changes | 500 products chosen by a hash with the seed: 225 prices up 10%, 225 down 10%, 50 unchanged. Changes are dated 1 April 2026 and marked `synthetic_change`. |
| Shopping events | Products are picked at random from the Kaggle file. `metric_value` is (satisfaction - 3) / 2. The event type (view, cart or purchase) and latency are random. Each message is marked `origin=simulated`. |
| Event times | Counted from the moment the producer starts, which it prints as "Replay start". These change on every run. |
| AI summary | Written by gpt-4.1-mini from 10 records and saved in `llm_summary.json`. |

The alert limit (average `metric_value` below 0) comes from the coursework brief. It is not a real company rule.

## 5. Setup

You need [uv](https://docs.astral.sh/uv/) and, for task 1.3, Java 17. Run this from the main folder on a Mac or Linux:

```bash
uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements.txt
```

### Runs without Azure

```bash
# Dashboard, using the saved copy of the Cosmos DB data
streamlit run phase3_serving/app.py

# Code checks, the same as GitHub Actions
ruff check .
python -m pytest phase4_mlops -v

# The next scripts look for their files in the current folder, so use a work folder
mkdir -p work
cp data/raw/consumer_electronics_sales_data.csv work/
cd work
python ../phase1_lakehouse/05_rdd_vs_dataframe.py
python ../phase2_streaming/producer.py --dry-run
python ../phase4_mlops/prepare_ml_data.py
```

### Needs Azure

The code uses my resource names, such as the storage account `globalmartdheena01`. Change them to your own.

1. **Phase 1:** run notebooks `00` to `04`, then `06`, in Azure Databricks. Download the exported CSV from `gold/exports/silver_clean`, rename it `silver_clean.csv` and put it in `work/`.
2. **Phase 2:** create the Event Hub and a Stream Analytics job with `asa_query.sql`. Zip the files inside `validation_function/` as `validation_function.zip`, then run `deploy_function.sh` next to it in Azure Cloud Shell. Start the job, then run `producer.py`.
3. **Phase 3:** run `cosmos_load_benchmark.py`. Load `silver_clean.csv` into an Azure Data Explorer table called `Products`, then run `kql_queries.kql`.
4. **Phase 4:** upload the two files from `prepare_ml_data.py` to an Azure ML AutoML job. Run `llm_inference.py`, then `content_safety_check.py`.

Run the Python scripts from `work/`, as above. Keys are read from environment variables and are never stored in the code:

| Script | Environment variables |
|---|---|
| `producer.py` | `EVENTHUB_CONNECTION_STRING` |
| `cosmos_load_benchmark.py` | `COSMOS_ENDPOINT`, `COSMOS_KEY` |
| `llm_inference.py` | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_DEPLOYMENT` (`gpt-4.1-mini`) |
| `content_safety_check.py` | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY` |

## 6. Main results

| Task | Result |
|---|---|
| 1.1 Lakehouse | 9,000 rows in Bronze and Silver, 0 rejected, 5 categories |
| 1.2 Price history | 9,000 rows became 9,450: 9,000 current and 450 closed. Running it again changed nothing. |
| 1.3 Spark comparison | Same answer both ways: 25 groups, 3,589 low-satisfaction rows. Median time: RDD 130 ms, DataFrame 97 ms. |
| 2.1 Producer | 600 events sent, 0 failed |
| 2.2 and 2.3 Streaming | 10-second windows saved to storage, and low-satisfaction alerts logged |
| 3.1 Cosmos DB cost | Point read 1.00 RU, single-partition query 2.82 RU, cross-partition query 12.19 RU |
| 3.2 Data Explorer | 9,000 records loaded, 3 KQL queries run |
| 4.1 AutoML | Best model: VotingEnsemble. On 1,800 unseen test rows: **weighted AUC 0.949, weighted F1 0.945** (validation: 0.966 and 0.963) |
| 4.2 AI summary | Passed the JSON and number checks on the first attempt |
| 4.3 Safety check | 6 of 8 test prompts gave the expected result. The violence and self-harm attack prompts were wrongly allowed. |

## 7. Differences from the brief

- **Task 1.3 ran on local Spark** with the same CSV, because serverless Databricks does not support RDDs or the Spark UI.
- **The Azure Function uses Flex Consumption with Event Grid** instead of Linux Consumption. Microsoft now calls the older plan legacy, and Event Grid suits this type of storage.
- **The LLM is `gpt-4.1-mini`** (version 2025-04-14), deployed in Microsoft Foundry as Global Standard in Japan East, because my student account had no quota for the newer `gpt-5` mini models.
- **The AI summary covers product 5875 plus 9 products of the same category and brand**, because each product has only one record.
- **The machine learning split is random, with the same yes/no balance in both files.** There are no real dates to split by, and no product appears in both files.

## 8. Limits

- `CustomerSatisfaction` may only be known after a purchase, so the model scores could be too optimistic.
- Gender is the model's strongest feature, so using it for real offers could be unfair.
- The AI summary check covers numbers, not every claim in the wording.
- The dashboard shows a sample of 1,000 products, 200 from each category.

The Generative AI Use Declaration is on page 2 of the technical report.
