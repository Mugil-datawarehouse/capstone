-- =====================================================================================
-- 08_streamlit_deploy.sql
-- Deploy the dashboard as a Streamlit in Snowflake app inside RETAIL360.MARTS.
--
-- Option A (Snowsight UI, simplest):
--   Projects > Streamlit > + Streamlit App > Database RETAIL360, Schema MARTS, warehouse WH_RETAIL360,
--   paste streamlit/streamlit_app.py into the editor, and add altair + pandas under Packages.
-- Option B (below): stage + CREATE STREAMLIT. Upload the files from the project root with SnowSQL:
--   snowsql -c retail360 -q "PUT file://streamlit/streamlit_app.py @RETAIL360.MARTS.STG_STREAMLIT/retail360 AUTO_COMPRESS=FALSE OVERWRITE=TRUE"
--   snowsql -c retail360 -q "PUT file://streamlit/environment.yml  @RETAIL360.MARTS.STG_STREAMLIT/retail360 AUTO_COMPRESS=FALSE OVERWRITE=TRUE"
-- =====================================================================================
USE ROLE ROLE_RETAIL_ENGINEER;
USE WAREHOUSE WH_RETAIL360;
USE SCHEMA RETAIL360.MARTS;

CREATE STAGE IF NOT EXISTS RETAIL360.MARTS.STG_STREAMLIT
    DIRECTORY  = (ENABLE = TRUE)
    ENCRYPTION = (TYPE = 'SNOWFLAKE_SSE')
    COMMENT    = 'Source files of the Retail360 Streamlit app';

-- (upload the two files with the PUT commands above, then:)
ALTER STAGE RETAIL360.MARTS.STG_STREAMLIT REFRESH;

CREATE OR REPLACE STREAMLIT RETAIL360.MARTS.RETAIL360_DASHBOARD
    ROOT_LOCATION   = '@RETAIL360.MARTS.STG_STREAMLIT/retail360'
    MAIN_FILE       = 'streamlit_app.py'
    QUERY_WAREHOUSE = WH_RETAIL360
    COMMENT         = 'Retail360 KPI dashboard (reads MARTS only)';

-- Analysts can open the app. The app queries MARTS, which is the only schema analysts can read.
GRANT USAGE ON STREAMLIT RETAIL360.MARTS.RETAIL360_DASHBOARD TO ROLE ROLE_RETAIL_ANALYST;

SHOW STREAMLITS IN SCHEMA RETAIL360.MARTS;
-- Open it in Snowsight: Projects > Streamlit > RETAIL360_DASHBOARD
