-- =====================================================================================
-- 04_sp_load_raw.sql
-- SP_LOAD_RAW: loads NEW files from the stage into the RAW tables and audits every run.
-- Run as ROLE_RETAIL_ENGINEER.
--
-- How it works
--   * For each entity (customers, products, promotions, orders, order_items) it runs
--       COPY INTO RAW.<TABLE> FROM (SELECT $1..$n, METADATA$FILENAME, METADATA$FILE_ROW_NUMBER
--                                   FROM @STG_RETAIL360_RAW/<entity>/)  ON_ERROR = CONTINUE
--     COPY INTO keeps per-file load metadata for 64 days, so files that were already loaded are
--     skipped automatically (no FORCE) -> the procedure is idempotent and safe to schedule daily.
--   * Bad rows are skipped (ON_ERROR = CONTINUE) and counted as ROWS_REJECTED.
--   * The COPY result (one row per file) is written to AUDIT_LOG: table, file, rows loaded,
--     rows rejected, status, load time.  If there is nothing new, a NO_NEW_FILES row is written.
--   * A failure on one table is caught, logged as FAILED, and the next table still runs.
--   * At the end the procedure RAISES if any table failed, so the calling task shows as FAILED
--     in TASK_HISTORY (and the dbt step must not run).
--
-- Usage:  CALL RETAIL360.RAW.SP_LOAD_RAW();            -- all entities
--         CALL RETAIL360.RAW.SP_LOAD_RAW('orders');    -- one entity
-- =====================================================================================
USE ROLE ROLE_RETAIL_ENGINEER;
USE WAREHOUSE WH_RETAIL360;
USE SCHEMA RETAIL360.RAW;

CREATE OR REPLACE PROCEDURE RETAIL360.RAW.SP_LOAD_RAW(P_ENTITY VARCHAR DEFAULT 'ALL')
RETURNS VARCHAR
LANGUAGE SQL
EXECUTE AS CALLER
AS
$$
DECLARE
    e_load_failed EXCEPTION (-20001, 'SP_LOAD_RAW: one or more tables failed to load - see RAW.AUDIT_LOG');
    v_run_id     VARCHAR DEFAULT UUID_STRING();
    v_stage      VARCHAR DEFAULT '@RETAIL360.RAW.STG_RETAIL360_RAW';   -- use @RETAIL360.RAW.STG_RETAIL360_S3 for an external stage
    v_select     VARCHAR;
    v_sql        VARCHAR;
    v_qid        VARCHAR;
    v_n_files    NUMBER;
    v_err        VARCHAR;
    v_tbl        VARCHAR;
    t_files      NUMBER DEFAULT 0;
    t_loaded     NUMBER DEFAULT 0;
    t_rejected   NUMBER DEFAULT 0;
    t_failed     NUMBER DEFAULT 0;
    c_entities   CURSOR FOR
        SELECT entity, table_name, ncols, target_cols
        FROM (VALUES
            ('customers',   'CUSTOMERS',   6, 'CUSTOMER_ID,CUSTOMER_NAME,EMAIL,CITY,REGISTRATION_DATE,LOYALTY_SCORE'),
            ('products',    'PRODUCTS',    6, 'PRODUCT_ID,PRODUCT_NAME,CATEGORY,PRICE,STOCK_QUANTITY,REORDER_LEVEL'),
            ('promotions',  'PROMOTIONS',  6, 'PROMOTION_ID,PROMOTION_NAME,DISCOUNT_PCT,APPLICABLE_CATEGORY,START_DATE,END_DATE'),
            ('orders',      'ORDERS',      5, 'ORDER_ID,CUSTOMER_ID,ORDER_DATE,STATUS,ORDER_TOTAL'),
            ('order_items', 'ORDER_ITEMS', 6, 'ORDER_ITEM_ID,ORDER_ID,PRODUCT_ID,QUANTITY,UNIT_PRICE,PROMOTION_ID')
        ) AS t(entity, table_name, ncols, target_cols)
        WHERE UPPER(:P_ENTITY) = 'ALL' OR UPPER(:P_ENTITY) = UPPER(entity);
BEGIN
    FOR rec IN c_entities DO
        v_tbl := rec.table_name;
        BEGIN
            -- positional select list: $1,$2,...,$n
            v_select := '';
            FOR i IN 1 TO rec.ncols DO
                v_select := v_select || '$' || i || ',';
            END FOR;

            v_sql := 'COPY INTO RETAIL360.RAW.' || rec.table_name
                  || ' (' || rec.target_cols || ',_SOURCE_FILE,_SOURCE_ROW_NUMBER)'
                  || ' FROM (SELECT ' || v_select || ' METADATA$FILENAME, METADATA$FILE_ROW_NUMBER'
                  || '       FROM ' || v_stage || '/' || rec.entity || '/)'
                  || ' FILE_FORMAT = (FORMAT_NAME = ''RETAIL360.RAW.FF_CSV_STANDARD'')'
                  || ' PATTERN = ''.*[.]csv'''
                  || ' ON_ERROR = CONTINUE';
            EXECUTE IMMEDIATE :v_sql;
            v_qid := SQLID;

            -- With nothing to load, COPY returns a single row that only has a "status" message.
            SELECT COUNT(*) INTO :v_n_files
              FROM TABLE(RESULT_SCAN(:v_qid))
             WHERE "status" IN ('LOADED', 'PARTIALLY_LOADED', 'LOAD_FAILED');

            IF (v_n_files = 0) THEN
                INSERT INTO RETAIL360.RAW.AUDIT_LOG (RUN_ID, TABLE_NAME, FILE_NAME, ROWS_LOADED, ROWS_REJECTED, STATUS)
                VALUES (:v_run_id, :v_tbl, NULL, 0, 0, 'NO_NEW_FILES');
            ELSE
                INSERT INTO RETAIL360.RAW.AUDIT_LOG
                    (RUN_ID, TABLE_NAME, FILE_NAME, ROWS_LOADED, ROWS_REJECTED, STATUS, ERROR_MESSAGE)
                SELECT :v_run_id,
                       :v_tbl,
                       "file",
                       "rows_loaded",
                       GREATEST("rows_parsed" - "rows_loaded", "errors_seen"),
                       CASE WHEN "status" = 'LOAD_FAILED'      THEN 'FAILED'
                            WHEN "status" = 'PARTIALLY_LOADED' THEN 'PARTIAL'
                            WHEN "errors_seen" > 0             THEN 'PARTIAL'
                            ELSE 'SUCCESS' END,
                       "first_error"
                  FROM TABLE(RESULT_SCAN(:v_qid))
                 WHERE "status" IN ('LOADED', 'PARTIALLY_LOADED', 'LOAD_FAILED');
            END IF;
        EXCEPTION
            WHEN OTHER THEN
                v_err := SQLERRM;
                INSERT INTO RETAIL360.RAW.AUDIT_LOG
                    (RUN_ID, TABLE_NAME, FILE_NAME, ROWS_LOADED, ROWS_REJECTED, STATUS, ERROR_MESSAGE)
                VALUES (:v_run_id, :v_tbl, NULL, 0, 0, 'FAILED', :v_err);
        END;
    END FOR;

    SELECT COUNT_IF(FILE_NAME IS NOT NULL), COALESCE(SUM(ROWS_LOADED), 0), COALESCE(SUM(ROWS_REJECTED), 0),
           COUNT_IF(STATUS = 'FAILED')
      INTO :t_files, :t_loaded, :t_rejected, :t_failed
      FROM RETAIL360.RAW.AUDIT_LOG
     WHERE RUN_ID = :v_run_id;

    IF (t_failed > 0) THEN
        RAISE e_load_failed;
    END IF;

    RETURN 'run_id=' || v_run_id || ' files=' || t_files || ' rows_loaded=' || t_loaded
        || ' rows_rejected=' || t_rejected || ' failed=' || t_failed;
END;
$$;