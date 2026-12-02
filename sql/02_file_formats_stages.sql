-- =====================================================================================
-- 02_file_formats_stages.sql
-- File format + internal stage (default) + optional external stage template.
-- Run as ROLE_RETAIL_ENGINEER.
-- =====================================================================================
USE ROLE ROLE_RETAIL_ENGINEER;
USE WAREHOUSE WH_RETAIL360;
USE SCHEMA RETAIL360.RAW;

-- Standard CSV format. All CSVs have a header row, so SKIP_HEADER = 1.
-- Values are loaded as text (RAW layer keeps data exactly as received); typing happens in dbt staging.
CREATE OR REPLACE FILE FORMAT RETAIL360.RAW.FF_CSV_STANDARD
    TYPE                         = CSV
    FIELD_DELIMITER              = ','
    SKIP_HEADER                  = 1
    FIELD_OPTIONALLY_ENCLOSED_BY = '"'
    TRIM_SPACE                   = FALSE            -- keep whitespace as-is; STAGING cleans it
    NULL_IF                      = ('')             -- empty string -> NULL (e.g. blank promotion_id / city)
    EMPTY_FIELD_AS_NULL          = TRUE
    ERROR_ON_COLUMN_COUNT_MISMATCH = TRUE           -- malformed rows are rejected, not silently loaded
    ENCODING                     = 'UTF8';

-- ---- Internal stage (works on every trial account) ----------------------------------
-- Folder layout:  @STG_RETAIL360_RAW/<entity>/<entity>_batch_NNN.csv
CREATE STAGE IF NOT EXISTS RETAIL360.RAW.STG_RETAIL360_RAW
    FILE_FORMAT = RETAIL360.RAW.FF_CSV_STANDARD
    DIRECTORY   = (ENABLE = TRUE)
    COMMENT     = 'Landing area for Retail360 CSV batches';

-- ---- External stage template (S3 / Azure / GCS) -------------------------------------
-- Needs a storage integration created by ACCOUNTADMIN. Uncomment and adapt, then point the
-- stored procedure at it via the STAGE_NAME constant, or simply keep using the internal stage.
--
-- USE ROLE ACCOUNTADMIN;
-- CREATE STORAGE INTEGRATION IF NOT EXISTS INT_RETAIL360_S3
--     TYPE = EXTERNAL_STAGE  STORAGE_PROVIDER = 'S3'  ENABLED = TRUE
--     STORAGE_AWS_ROLE_ARN = 'arn:aws:iam::<account-id>:role/<role>'
--     STORAGE_ALLOWED_LOCATIONS = ('s3://<bucket>/retail360/');
-- GRANT USAGE ON INTEGRATION INT_RETAIL360_S3 TO ROLE ROLE_RETAIL_ENGINEER;
-- USE ROLE ROLE_RETAIL_ENGINEER;
-- CREATE STAGE RETAIL360.RAW.STG_RETAIL360_S3
--     URL = 's3://<bucket>/retail360/'  STORAGE_INTEGRATION = INT_RETAIL360_S3
--     FILE_FORMAT = RETAIL360.RAW.FF_CSV_STANDARD;

SHOW STAGES IN SCHEMA RETAIL360.RAW;
