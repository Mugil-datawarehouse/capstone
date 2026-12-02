-- =====================================================================================
-- 03_raw_tables_audit.sql
-- RAW tables (source columns as VARCHAR, loaded as-is) + load-lineage columns + AUDIT_LOG.
-- Run as ROLE_RETAIL_ENGINEER.
--
-- Convention used by SP_LOAD_RAW: the FIRST columns map 1:1 to the CSV columns in file order;
-- every column starting with "_" is metadata populated by the load.
-- =====================================================================================
USE ROLE ROLE_RETAIL_ENGINEER;
USE WAREHOUSE WH_RETAIL360;
USE SCHEMA RETAIL360.RAW;

CREATE OR REPLACE TABLE CUSTOMERS (
    CUSTOMER_ID        VARCHAR,
    CUSTOMER_NAME      VARCHAR,
    EMAIL              VARCHAR,
    CITY               VARCHAR,
    REGISTRATION_DATE  VARCHAR,
    LOYALTY_SCORE      VARCHAR,
    _SOURCE_FILE       VARCHAR,
    _SOURCE_ROW_NUMBER NUMBER,
    _LOADED_AT         TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
) DATA_RETENTION_TIME_IN_DAYS = 1;

CREATE OR REPLACE TABLE PRODUCTS (
    PRODUCT_ID         VARCHAR,
    PRODUCT_NAME       VARCHAR,
    CATEGORY           VARCHAR,
    PRICE              VARCHAR,
    STOCK_QUANTITY     VARCHAR,
    REORDER_LEVEL      VARCHAR,
    _SOURCE_FILE       VARCHAR,
    _SOURCE_ROW_NUMBER NUMBER,
    _LOADED_AT         TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
) DATA_RETENTION_TIME_IN_DAYS = 1;

CREATE OR REPLACE TABLE PROMOTIONS (
    PROMOTION_ID        VARCHAR,
    PROMOTION_NAME      VARCHAR,
    DISCOUNT_PCT        VARCHAR,
    APPLICABLE_CATEGORY VARCHAR,
    START_DATE          VARCHAR,
    END_DATE            VARCHAR,
    _SOURCE_FILE        VARCHAR,
    _SOURCE_ROW_NUMBER  NUMBER,
    _LOADED_AT          TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
) DATA_RETENTION_TIME_IN_DAYS = 1;

CREATE OR REPLACE TABLE ORDERS (
    ORDER_ID           VARCHAR,
    CUSTOMER_ID        VARCHAR,
    ORDER_DATE         VARCHAR,
    STATUS             VARCHAR,
    ORDER_TOTAL        VARCHAR,
    _SOURCE_FILE       VARCHAR,
    _SOURCE_ROW_NUMBER NUMBER,
    _LOADED_AT         TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
) DATA_RETENTION_TIME_IN_DAYS = 1;

CREATE OR REPLACE TABLE ORDER_ITEMS (
    ORDER_ITEM_ID      VARCHAR,
    ORDER_ID           VARCHAR,
    PRODUCT_ID         VARCHAR,
    QUANTITY           VARCHAR,
    UNIT_PRICE         VARCHAR,
    PROMOTION_ID       VARCHAR,
    _SOURCE_FILE       VARCHAR,
    _SOURCE_ROW_NUMBER NUMBER,
    _LOADED_AT         TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
) DATA_RETENTION_TIME_IN_DAYS = 1;

-- ---- Audit table: one row per table + file per run ---------------------------------
CREATE TABLE IF NOT EXISTS AUDIT_LOG (
    AUDIT_ID      NUMBER AUTOINCREMENT,
    RUN_ID        VARCHAR,                                  -- groups all rows of one procedure call
    TABLE_NAME    VARCHAR,
    FILE_NAME     VARCHAR,                                  -- NULL for NO_NEW_FILES / table-level errors
    ROWS_LOADED   NUMBER,
    ROWS_REJECTED NUMBER,
    STATUS        VARCHAR,                                  -- SUCCESS | PARTIAL | FAILED | NO_NEW_FILES
    ERROR_MESSAGE VARCHAR,
    LOAD_TIME     TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

SHOW TABLES IN SCHEMA RETAIL360.RAW;
