-- =====================================================================================
-- 01_roles_warehouse_database.sql
-- Roles, dedicated warehouse, resource monitor, database and schemas.
-- Run in Snowsight (or SnowSQL) as ACCOUNTADMIN.
--
-- Naming: ROLE_ roles | WH_ warehouses | FF_ file formats | STG_ stages | SP_ procedures
--         TSK_ tasks  | AUDIT_LOG audit table | RM_ resource monitors
-- =====================================================================================
USE ROLE ACCOUNTADMIN;

-- ---- Roles --------------------------------------------------------------------------
CREATE ROLE IF NOT EXISTS ROLE_RETAIL_ENGINEER COMMENT = 'Retail360 engineering: read/write on all schemas, runs loads, tasks and dbt';
CREATE ROLE IF NOT EXISTS ROLE_RETAIL_ANALYST  COMMENT = 'Retail360 analysts: read-only on MARTS';
GRANT ROLE ROLE_RETAIL_ENGINEER TO ROLE SYSADMIN;
GRANT ROLE ROLE_RETAIL_ANALYST  TO ROLE ROLE_RETAIL_ENGINEER;      -- engineers can always test what analysts see

-- Give both roles to the current user (add other users the same way)
SET me = CURRENT_USER();
GRANT ROLE ROLE_RETAIL_ENGINEER TO USER IDENTIFIER($me);
GRANT ROLE ROLE_RETAIL_ANALYST  TO USER IDENTIFIER($me);

-- Account-level privileges needed to schedule and monitor tasks
GRANT EXECUTE TASK ON ACCOUNT TO ROLE ROLE_RETAIL_ENGINEER;
GRANT MONITOR EXECUTION ON ACCOUNT TO ROLE ROLE_RETAIL_ENGINEER;
GRANT IMPORTED PRIVILEGES ON DATABASE SNOWFLAKE TO ROLE ROLE_RETAIL_ENGINEER;   -- ACCOUNT_USAGE (credits, query history)

-- ---- Warehouse: X-Small, auto-suspend after 60s, auto-resume -------------------------
CREATE WAREHOUSE IF NOT EXISTS WH_RETAIL360
    WAREHOUSE_SIZE      = 'XSMALL'
    AUTO_SUSPEND        = 60
    AUTO_RESUME         = TRUE
    INITIALLY_SUSPENDED = TRUE
    COMMENT             = 'Dedicated Retail360 warehouse (loads, dbt, Streamlit)';

-- Credit guard-rail for a trial account: notify at 80%, suspend at 100% of 10 credits per month
CREATE RESOURCE MONITOR IF NOT EXISTS RM_RETAIL360
    WITH CREDIT_QUOTA = 10 FREQUENCY = MONTHLY START_TIMESTAMP = IMMEDIATELY
    TRIGGERS ON 80 PERCENT DO NOTIFY
             ON 100 PERCENT DO SUSPEND;
ALTER WAREHOUSE WH_RETAIL360 SET RESOURCE_MONITOR = RM_RETAIL360;

GRANT USAGE, OPERATE, MONITOR ON WAREHOUSE WH_RETAIL360 TO ROLE ROLE_RETAIL_ENGINEER;
GRANT USAGE                   ON WAREHOUSE WH_RETAIL360 TO ROLE ROLE_RETAIL_ANALYST;

-- ---- Database and schemas -----------------------------------------------------------
CREATE DATABASE IF NOT EXISTS RETAIL360 COMMENT = 'Retail360 retail analytics platform';
CREATE SCHEMA IF NOT EXISTS RETAIL360.RAW          COMMENT = 'Original CSV data loaded as-is (all VARCHAR) + audit';
CREATE SCHEMA IF NOT EXISTS RETAIL360.STAGING      COMMENT = 'Cleaned and standardized tables (dbt stg_*)';
CREATE SCHEMA IF NOT EXISTS RETAIL360.INTERMEDIATE COMMENT = 'Derived metrics and business logic (dbt int_*)';
CREATE SCHEMA IF NOT EXISTS RETAIL360.MARTS        COMMENT = 'Dimension and fact tables for analytics (dbt dim_/fct_/snap_) + Streamlit app';

-- ---- Engineer: full read/write ------------------------------------------------------
GRANT ALL PRIVILEGES ON DATABASE RETAIL360 TO ROLE ROLE_RETAIL_ENGINEER;
GRANT ALL PRIVILEGES ON ALL    SCHEMAS IN DATABASE RETAIL360 TO ROLE ROLE_RETAIL_ENGINEER;
GRANT ALL PRIVILEGES ON FUTURE SCHEMAS IN DATABASE RETAIL360 TO ROLE ROLE_RETAIL_ENGINEER;

-- ---- Analyst: read-only on MARTS ----------------------------------------------------
GRANT USAGE  ON DATABASE RETAIL360        TO ROLE ROLE_RETAIL_ANALYST;
GRANT USAGE  ON SCHEMA   RETAIL360.MARTS  TO ROLE ROLE_RETAIL_ANALYST;
GRANT SELECT ON ALL    TABLES IN SCHEMA RETAIL360.MARTS TO ROLE ROLE_RETAIL_ANALYST;
GRANT SELECT ON FUTURE TABLES IN SCHEMA RETAIL360.MARTS TO ROLE ROLE_RETAIL_ANALYST;
GRANT SELECT ON ALL    VIEWS  IN SCHEMA RETAIL360.MARTS TO ROLE ROLE_RETAIL_ANALYST;
GRANT SELECT ON FUTURE VIEWS  IN SCHEMA RETAIL360.MARTS TO ROLE ROLE_RETAIL_ANALYST;
-- No grants on RAW / STAGING / INTERMEDIATE for analysts.

-- Make the engineer the default role for day-to-day work
ALTER USER IDENTIFIER($me) SET DEFAULT_ROLE = 'ROLE_RETAIL_ENGINEER' DEFAULT_WAREHOUSE = 'WH_RETAIL360';

-- ---- Verify -------------------------------------------------------------------------
SHOW WAREHOUSES LIKE 'WH_RETAIL360';
SHOW SCHEMAS IN DATABASE RETAIL360;
SHOW GRANTS TO ROLE ROLE_RETAIL_ANALYST;
