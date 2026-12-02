-- =====================================================================================
-- 06_time_travel_and_clone.sql
-- Time Travel query + zero-copy clone on RAW.ORDERS, and how they are used in this project.
-- Run as ROLE_RETAIL_ENGINEER, AFTER the first load.
-- =====================================================================================
USE ROLE ROLE_RETAIL_ENGINEER;
USE WAREHOUSE WH_RETAIL360;
USE SCHEMA RETAIL360.RAW;

-- ---- 1. Time Travel -------------------------------------------------------------------
SELECT COUNT(*) AS rows_now FROM RAW.ORDERS;

-- Row count 10 minutes ago (run after batch 2 is loaded to see the difference)
SELECT COUNT(*) AS rows_10_min_ago FROM RAW.ORDERS AT (OFFSET => -60 * 10);

-- Row count just before a specific statement (take the query id from the load / QUERY_HISTORY)
-- SELECT COUNT(*) FROM RAW.ORDERS BEFORE (STATEMENT => '<query_id_of_the_COPY>');

-- Simulate an accident, then recover it (on a clone, so real data stays safe)
CREATE OR REPLACE TABLE RAW.ORDERS_DEMO CLONE RAW.ORDERS;
SET before_ts = (SELECT CURRENT_TIMESTAMP());
DELETE FROM RAW.ORDERS_DEMO WHERE STATUS ILIKE 'cancel%';             -- oops
SELECT COUNT(*) AS rows_after_bad_delete FROM RAW.ORDERS_DEMO;
SELECT COUNT(*) AS rows_recoverable      FROM RAW.ORDERS_DEMO AT (TIMESTAMP => $before_ts);

INSERT INTO RAW.ORDERS_DEMO
    SELECT * FROM RAW.ORDERS_DEMO AT (TIMESTAMP => $before_ts) WHERE STATUS ILIKE 'cancel%';
SELECT COUNT(*) AS rows_restored FROM RAW.ORDERS_DEMO;
DROP TABLE RAW.ORDERS_DEMO;

-- ---- 2. Zero-copy clone ---------------------------------------------------------------
-- A clone shares the micro-partitions of the source: instant, no extra storage until data diverges.
CREATE OR REPLACE TABLE RAW.ORDERS_CLONE CLONE RAW.ORDERS;
SELECT (SELECT COUNT(*) FROM RAW.ORDERS) AS source_rows, (SELECT COUNT(*) FROM RAW.ORDERS_CLONE) AS clone_rows;

-- Prove independence: a change on the clone does not touch the source.
UPDATE RAW.ORDERS_CLONE SET STATUS = 'TEST' WHERE ORDER_ID = (SELECT MIN(ORDER_ID) FROM RAW.ORDERS_CLONE);
SELECT 'source' AS tbl, COUNT(*) AS test_rows FROM RAW.ORDERS       WHERE STATUS = 'TEST'
UNION ALL
SELECT 'clone',         COUNT(*)              FROM RAW.ORDERS_CLONE WHERE STATUS = 'TEST';

-- Storage owned by the clone (only diverged partitions)
SELECT TABLE_NAME, ACTIVE_BYTES, TIME_TRAVEL_BYTES, CLONE_GROUP_ID
FROM RETAIL360.INFORMATION_SCHEMA.TABLE_STORAGE_METRICS
WHERE TABLE_SCHEMA = 'RAW' AND TABLE_NAME IN ('ORDERS', 'ORDERS_CLONE');

DROP TABLE RAW.ORDERS_CLONE;

-- Whole-database clone for a dbt dev sandbox (also zero-copy):
-- CREATE DATABASE RETAIL360_DEV CLONE RETAIL360;

/* ---- How Time Travel and cloning are used in Retail360 -------------------------------
   Time Travel
   - Recover from a bad load: if SP_LOAD_RAW loads a wrong or duplicated file, query RAW with AT/BEFORE
     to a point before the COPY and restore the rows; UNDROP TABLE if a table was dropped.
   - Audit: answer "what did the dashboard show yesterday?" by querying MARTS tables AT a past time.
   - Debug dbt: compare a mart before/after a failed run to see exactly which rows changed.
   - Retention: RAW tables are set to 1 day (the Standard-edition maximum; Enterprise allows up to 90).
   Zero-copy clone
   - Dev/test sandbox: CREATE DATABASE RETAIL360_DEV CLONE RETAIL360; point a dbt dev target at it and
     test model changes on real data without paying for extra storage.
   - Safe refresh rehearsal: clone RAW/MARTS before loading batch 2; if tests fail, swap back.
   - Point-in-time copy before risky changes (e.g. changing the staging cleaning rules).
   --------------------------------------------------------------------------------------- */
