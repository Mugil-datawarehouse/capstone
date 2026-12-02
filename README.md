# Retail360 – Retail Analytics on Snowflake + dbt + Streamlit

End-to-end data-engineering project: synthetic retail data → Snowflake (RAW) → dbt (STAGING → INTERMEDIATE → MARTS, with snapshots and tests) → Streamlit in Snowflake dashboard, refreshed by a Snowflake Task and `dbt build`.

## Business scope and KPIs
| Area | Metrics |
|---|---|
| Customer 360 | lifetime value (LTV), last purchase, days since last purchase, loyalty tier (Bronze / Silver / Gold) |
| Sales performance | top-selling products, revenue by category and month, AOV |
| Order health | cancellation rate, return rate, AOV, repeat purchase rate |
| Inventory | low-stock and high-demand products, estimated days of stock left |
| Promotions | revenue and units during vs outside the promotion window, uplift % |

## Architecture
```mermaid
flowchart LR
    G[generate_data.py<br/>profile_data.py] -->|CSV batches| S[(Internal stage<br/>STG_RETAIL360_RAW)]
    S -->|TSK_LOAD_RAW_DAILY<br/>SP_LOAD_RAW + AUDIT_LOG| RAW
    subgraph RETAIL360 database
      RAW --> STG[STAGING<br/>stg_*] --> INT[INTERMEDIATE<br/>int_*] --> MARTS[MARTS<br/>dim_* fct_* snap_*]
      STG --> MARTS
    end
    DBT[dbt build<br/>models + tests + snapshots] -.-> STG
    MARTS --> APP[Streamlit in Snowflake<br/>RETAIL360_DASHBOARD]
    MARTS -.optional.-> PBI[Power BI]
```

## Project structure
```
Retail360/
├── README.md
├── docs/
│   ├── ERD.md                       ERD (source + marts) and lineage, Mermaid
│   ├── DATA_DICTIONARY.md           every layer, column and KPI definition
│   ├── data_profile_batch_001.txt   profiling output (rows, nulls, duplicates, ranges, realism checks)
│   └── data_profile_batch_002.txt
├── scripts/
│   ├── generate_data.py             repeatable synthetic data generator (seeded, any number of batches)
│   ├── profile_data.py              pre-load profiling + realism checks
│   ├── run_pipeline.ps1             upload/load (optional) -> dbt build -> review failed tests
│   ├── validate_models_local.py     runs all dbt models + tests in DuckDB (no Snowflake needed)
│   └── smoke_test_streamlit.py      drives every dashboard page/filter against the DuckDB marts
├── data/
│   ├── batch_001/                   initial load, 2024-01-01 .. 2025-09-30
│   └── batch_002/                   refresh simulation, October 2025
├── sql/                             Snowflake scripts, run in order 01 -> 09
│   ├── 01_roles_warehouse_database.sql   roles, WH_RETAIL360, resource monitor, RETAIL360 + 4 schemas, grants
│   ├── 02_file_formats_stages.sql        FF_CSV_STANDARD, STG_RETAIL360_RAW (+ external stage template)
│   ├── 03_raw_tables_audit.sql           RAW tables + AUDIT_LOG
│   ├── 04_sp_load_raw.sql                SP_LOAD_RAW (Snowflake Scripting)
│   ├── 05_tasks.sql                      TSK_LOAD_RAW_DAILY
│   ├── 06_time_travel_and_clone.sql      Time Travel query + zero-copy clone + how we use them
│   ├── 07_monitoring.sql                 task history, query history, credits
│   ├── 08_streamlit_deploy.sql           deploy the app
│   ├── 09_verify_snapshots.sql           prove snapshots captured the batch-2 changes
│   └── upload_batch.snowsql              SnowSQL: PUT files + call SP_LOAD_RAW
├── dbt_retail360/
│   ├── dbt_project.yml  packages.yml (dbt_utils)  profiles.yml (env-var based)
│   ├── macros/          generate_schema_name, latest_record, standardize_order_status, loyalty_tier, as_of_date
│   ├── models/staging/       sources.yml, stg_* (5)
│   ├── models/intermediate/  int_customer_ltv, int_order_metrics, int_product_stock_status,
│   │                         int_promotion_performance, int_order_items_enriched (shared line-revenue logic)
│   ├── models/marts/         dim_customers, dim_products, dim_promotions, fct_orders, fct_order_items
│   ├── snapshots/            snap_customers (city, email, loyalty_score), snap_products (price, category)
│   └── tests/                4 custom business-rule tests
└── streamlit/
    ├── streamlit_app.py      4-page dashboard
    └── environment.yml
```

## Naming conventions
`ROLE_` roles · `WH_` warehouses · `FF_` file formats · `STG_` stages · `SP_` procedures · `TSK_` tasks · `RM_` resource monitor · `AUDIT_LOG` · dbt: `stg_` `int_` `dim_` `fct_` `snap_`.

## Data design (section 3)
`generate_data.py` is deterministic (`--seed`, default 42). Re-running it reproduces identical files; batch *N* always builds on batches 1..*N−1*.

| Requirement | How it is met | Result in batch 1 (see `docs/data_profile_batch_001.txt`) |
|---|---|---|
| Skewed spend | customer activity ~ lognormal(σ=1.3) | top 20% of customers = 70.5% of revenue; top 1% = 17% |
| Seasonality | monthly factors (Oct 1.5×, Nov 1.7×, Dec 1.35×) + 1.5%/month growth | ~2,000–2,300 orders in Oct–Nov vs ~900–1,300 in other months |
| 5–8% cancelled, 3–5% returned | per-order probabilities 6.5% / 4% | 6.3% / 4.1% |
| Few products below reorder level, a few with unusual sales | 7 products forced below reorder level; 6 products with 4× popularity | 7 below reorder; 6 products with >3× average units |
| Promotion lift | 20 promotions with category demand boost and 85% line take-up | +60% to +170% daily units vs the 28 days before the window |

Realistic mess is injected on purpose so STAGING has real work: ~1% duplicate customers, ~0.3% duplicate orders, status variants (`completed`, `COMPLETED`, ` Completed `, `Canceled`), padded/upper-case names and emails, ~2% blank cities, mixed-case categories.

### Batch 2 (refresh simulation, October 2025)
2,489 new orders (5,522 lines), 87 new customers, **17 city changes, 8 e-mail changes, 60 loyalty-score changes**, **11 product price changes and 2 category changes**, 20 earlier orders restated Completed → Returned, 2 new promotions.
Generate more: `python scripts/generate_data.py --batches 4` → `batch_003` (November), `batch_004` (December).

## Setup and run

### Prerequisites
Python 3.10+, `pip install dbt-snowflake`, SnowSQL, a Snowflake trial account.

### 0. Generate and profile the data
```powershell
python scripts/generate_data.py           # batches 1 and 2 -> data/
python scripts/profile_data.py --batch 1  # row counts, nulls, duplicates, ranges, realism checks
```

### 1. Snowflake objects (Snowsight worksheet or SnowSQL, in this order)
Run `sql/01` … `sql/05` (01 as ACCOUNTADMIN, 02–05 as `ROLE_RETAIL_ENGINEER`).
SnowSQL connection (`~/.snowsql/config`):
```ini
[connections.retail360]
accountname = <orgname>-<account>
username    = <user>
authenticator = snowflake      # password prompt
rolename    = ROLE_RETAIL_ENGINEER
warehousename = WH_RETAIL360
dbname      = RETAIL360
schemaname  = RAW
```
> `05_tasks.sql` resumes the daily task *and* executes it once. Run it after the files are staged, or let it log `NO_NEW_FILES`.

### 2. Load batch 1 and build
```powershell
$env:SNOWFLAKE_ACCOUNT="<orgname>-<account>"; $env:SNOWFLAKE_USER="<user>"; $env:SNOWFLAKE_PASSWORD="<password>"
.\scripts\run_pipeline.ps1 -Batch 1
```
This `PUT`s the five CSVs into `@STG_RETAIL360_RAW/<entity>/`, calls `SP_LOAD_RAW`, runs `dbt deps` + `dbt build`, and lists failed tests. A non-zero exit code means **do not publish the marts**.

### 3. Time Travel and clone
Run `sql/06_time_travel_and_clone.sql` after the first load (the usage notes are at the bottom of the file).

### 4. Dashboard
`sql/08_streamlit_deploy.sql` (or Snowsight → Projects → Streamlit → + Streamlit App, database `RETAIL360`, schema `MARTS`, paste `streamlit/streamlit_app.py`, add `altair` and `pandas`).
Pages: **Customer 360**, **Sales & Revenue**, **Inventory Monitoring**, **Promotion Impact**. Sidebar filters: date range, product category, loyalty tier, promotion.

### 5. Documentation
```powershell
cd dbt_retail360
dbt docs generate     # needs a Snowflake connection for the catalog
dbt docs serve
```

## How the pipeline works

**RAW** – `SP_LOAD_RAW` runs one `COPY INTO … FROM (SELECT $1..$n, METADATA$FILENAME, METADATA$FILE_ROW_NUMBER …) ON_ERROR = CONTINUE` per entity. Snowflake remembers loaded files for 64 days, so re-running never double-loads. Each file produces an `AUDIT_LOG` row (table, file, rows loaded, rows rejected, status, load time). A failure on one table is caught and logged, the others still load, and the procedure raises at the end so the task shows as failed.

**STAGING** – typing (`try_to_*`), trimming, casing, status standardization, blank → NULL, and duplicate removal. RAW is append-only, so each key can occur many times; the row from the newest file wins (`latest_record` macro).

**INTERMEDIATE** – business logic. Revenue is defined once in `int_order_items_enriched` (quantity × unit price × (1 − discount%), Completed orders only).
* Loyalty tier: Gold ≥ INR 150,000 lifetime spend (about 15% of buyers), Silver ≥ 40,000, else Bronze.
* LOW_STOCK: stock below reorder level, or under 7 days of stock left. HIGH_DEMAND: 30-day units ≥ 3× the average product.
* Promotion uplift: average daily value in the window vs the 28 days before it, for the applicable category (a seasonality-safe comparison). "Outside the window" revenue and units over all other days are also reported.
* All thresholds are dbt `vars` in `dbt_project.yml`.
* "Today" is the latest order date in the data (`as_of_date`), so results are reproducible for simulated batches. Pin or replace it with `current_date()` for a live system.

**MARTS** – `dim_customers`, `dim_products`, `dim_promotions`, `fct_orders`, `fct_order_items`; the analyst role can read only this schema.

**Snapshots** – `snap_customers` (city, email, loyalty_score) and `snap_products` (price, category), `check` strategy on the cleaned staging tables, so whitespace/case noise never creates false versions. Stock quantity is deliberately not tracked.

### Tests
* Staging/intermediate/marts: `unique`, `not_null`, `relationships`, `accepted_values`, plus `dbt_utils.accepted_range` and `dbt_utils.unique_combination_of_columns`.
* Custom business rules (`dbt_retail360/tests/`):
  1. `assert_order_total_matches_line_items` – order total = sum of discounted lines
  2. `assert_promotion_applied_within_window` – promotions only on orders inside their window
  3. `assert_ltv_equals_completed_revenue` – customer LTV reconciles to order revenue
  4. `assert_promotion_window_valid` – end ≥ start, discount between 0 and 90%

## Refresh simulation (section 7)
```powershell
.\scripts\run_pipeline.ps1 -Batch 2        # upload batch 2, SP_LOAD_RAW, dbt build (snapshots run too)
```
Then in Snowsight run `sql/09_verify_snapshots.sql`. You should see superseded rows (`dbt_valid_to` set) for ≈17 city, 8 e-mail and 60 loyalty-score changes, and ≈11 price / 2 category changes, with the new values current. October orders and the 20 restated returns also show in `fct_orders`.
> Run `dbt build` once after batch 1 *before* loading batch 2, so the snapshots hold the "before" version. Snapshots only record changes they have seen.

## Automation and monitoring
* `TSK_LOAD_RAW_DAILY` (02:00 IST) calls `SP_LOAD_RAW` on `WH_RETAIL360` (X-Small, auto-suspend 60 s). `ALTER TASK … SUSPEND` pauses it.
* dbt Core runs from the command line after the load (`run_pipeline.ps1`; it can also be scheduled with Windows Task Scheduler or a CI job).
* `sql/07_monitoring.sql`: audit log, `TASK_HISTORY`, `QUERY_HISTORY`, warehouse credits (`WAREHOUSE_METERING_HISTORY`), resource monitor `RM_RETAIL360` (10 credits/month, notify at 80%, suspend at 100%).

## Optional – Power BI
Connect Power BI Desktop to Snowflake (`<account>.snowflakecomputing.com`, warehouse `WH_RETAIL360`, role `ROLE_RETAIL_ANALYST`, database `RETAIL360`, schema `MARTS`). Import `dim_*` and `fct_*`, relate on the keys in `docs/ERD.md`, and reuse the KPI definitions in `docs/DATA_DICTIONARY.md` (e.g. cancellation rate = `AVERAGE(fct_orders[is_cancelled])`). Not built here.

## What was verified, and what was not
Verified locally (no Snowflake account was available while building this):
* The data generator and profiler ran, and the profile matches the realism targets.
* `dbt deps` and `dbt parse` succeed (15 models, 2 snapshots, 89 tests).
* `python scripts/validate_models_local.py --batches 1 2` runs all 15 models in DuckDB and passes every generic and custom test, on batch 1 and on batches 1+2. Snowflake SQL is transpiled with sqlglot, so this checks the logic, **not** Snowflake-specific behavior.
* `python scripts/smoke_test_streamlit.py` renders all four dashboard pages and several filter combinations with no errors (DuckDB stands in for the Snowpark session).

**Not run against a real Snowflake account:** the SQL scripts in `sql/`, `SP_LOAD_RAW`, the task, `dbt build`/snapshots on Snowflake, and the Streamlit-in-Snowflake deployment. Expect to fix small things on the first run, most likely in `SP_LOAD_RAW` (COPY result handling) and the trial account's edition/MFA settings (use key-pair auth in `profiles.yml` if MFA is enforced). Time Travel retention is set to 1 day (the Standard-edition maximum), and credits/query-history figures can only be read from your own account after you run the pipeline.
