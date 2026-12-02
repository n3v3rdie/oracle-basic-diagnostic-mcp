-- Runs as SYS during first container init (gvenzl/oracle-free).
ALTER SESSION SET CONTAINER = FREEPDB1;

-- APP_USER (diag_ro) is created by the image before init scripts.
GRANT CREATE SESSION TO diag_ro;
GRANT SELECT ANY DICTIONARY TO diag_ro;
GRANT SELECT_CATALOG_ROLE TO diag_ro;
GRANT EXECUTE ON DBMS_XPLAN TO diag_ro;

-- Explicit V_$ / GV_$ grants (belt and suspenders for environments without ANY DICTIONARY)
BEGIN
  FOR r IN (
    SELECT 'GRANT SELECT ON SYS.' || view_name || ' TO diag_ro' AS ddl
    FROM (
      SELECT 'V_$DATABASE' AS view_name FROM dual UNION ALL
      SELECT 'V_$VERSION' FROM dual UNION ALL
      SELECT 'V_$INSTANCE' FROM dual UNION ALL
      SELECT 'GV_$INSTANCE' FROM dual UNION ALL
      SELECT 'V_$SESSION' FROM dual UNION ALL
      SELECT 'GV_$SESSION' FROM dual UNION ALL
      SELECT 'V_$SQLSTATS' FROM dual UNION ALL
      SELECT 'GV_$SQLSTATS' FROM dual UNION ALL
      SELECT 'V_$SQL' FROM dual UNION ALL
      SELECT 'GV_$SQL' FROM dual UNION ALL
      SELECT 'V_$SESSION_LONGOPS' FROM dual UNION ALL
      SELECT 'GV_$SESSION_LONGOPS' FROM dual UNION ALL
      SELECT 'V_$SGA' FROM dual UNION ALL
      SELECT 'V_$SGAINFO' FROM dual UNION ALL
      SELECT 'V_$PGASTAT' FROM dual UNION ALL
      SELECT 'V_$TEMPSEG_USAGE' FROM dual UNION ALL
      SELECT 'GV_$TEMPSEG_USAGE' FROM dual UNION ALL
      SELECT 'V_$TEMP_EXTENT_POOL' FROM dual UNION ALL
      SELECT 'V_$UNDOSTAT' FROM dual UNION ALL
      SELECT 'V_$RSRCPDBMETRIC' FROM dual UNION ALL
      SELECT 'GV_$RSRCPDBMETRIC' FROM dual UNION ALL
      SELECT 'V_$CONTAINERS' FROM dual
    )
  ) LOOP
    BEGIN
      EXECUTE IMMEDIATE r.ddl;
    EXCEPTION
      WHEN OTHERS THEN
        NULL; -- ignore missing views on this edition
    END;
  END LOOP;
END;
/

-- Generate a bit of SQL activity for top_sql / sqlstats smoke
CREATE TABLE diag_ro.smoke_demo (
  id NUMBER PRIMARY KEY,
  payload VARCHAR2(100)
);

BEGIN
  FOR i IN 1 .. 100 LOOP
    INSERT INTO diag_ro.smoke_demo (id, payload) VALUES (i, 'row-' || i);
  END LOOP;
  COMMIT;
END;
/

CREATE OR REPLACE PROCEDURE diag_ro.smoke_load AS
  v_cnt NUMBER;
BEGIN
  SELECT COUNT(*) INTO v_cnt FROM diag_ro.smoke_demo;
  SELECT COUNT(*) INTO v_cnt FROM diag_ro.smoke_demo WHERE id > 10;
END;
/

BEGIN
  FOR i IN 1 .. 20 LOOP
    diag_ro.smoke_load;
  END LOOP;
END;
/
