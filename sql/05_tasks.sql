-- =====================================================================================
-- 05_tasks.sql
-- Scheduled refresh: a daily task calls SP_LOAD_RAW to bring newly arrived files into RAW.
-- dbt build is run from the command line right after (see README / scripts/run_pipeline.ps1),
-- because dbt Core is not executed inside Snowflake in this project.
-- Run as ROLE_RETAIL_ENGINEER (needs EXECUTE TASK, granted in script 01).
-- =====================================================================================
USE ROLE ROLE_RETAIL_ENGINEER;
USE WAREHOUSE WH_RETAIL360;
USE SCHEMA RETAIL360.RAW;

-- Daily at 02:00 IST, using the dedicated warehouse (auto-resumes, auto-suspends after 60 s).
-- Task runs that find no new files cost ~1 s of X-Small compute (the warehouse minimum billing is 60 s).
CREATE OR REPLACE TASK RETAIL360.RAW.TSK_LOAD_RAW_DAILY
    WAREHOUSE = WH_RETAIL360
    SCHEDULE  = 'USING CRON 0 2 * * * Asia/Kolkata'
    COMMENT   = 'Daily load of newly arrived CSV files from STG_RETAIL360_RAW into RAW'
AS
    CALL RETAIL360.RAW.SP_LOAD_RAW();

-- Tasks are created suspended. Resume to activate the schedule.
ALTER TASK RETAIL360.RAW.TSK_LOAD_RAW_DAILY RESUME;

-- Run it on demand (e.g. during the refresh simulation) without waiting for 02:00
EXECUTE TASK RETAIL360.RAW.TSK_LOAD_RAW_DAILY;

SHOW TASKS IN SCHEMA RETAIL360.RAW;

-- To pause the schedule (e.g. to save credits between demos):
-- ALTER TASK RETAIL360.RAW.TSK_LOAD_RAW_DAILY SUSPEND;
