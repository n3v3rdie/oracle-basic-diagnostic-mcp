from __future__ import annotations

QUERIES: dict[str, str] = {
    "capabilities.identity": """
SELECT
  i.instance_name,
  i.host_name,
  i.version,
  i.status,
  d.name            AS db_name,
  d.dbid,
  d.db_unique_name,
  d.database_role,
  d.open_mode,
  d.log_mode,
  d.cdb,
  SYS_CONTEXT('USERENV', 'CON_ID')   AS con_id,
  SYS_CONTEXT('USERENV', 'CON_NAME') AS con_name,
  SYS_CONTEXT('USERENV', 'SESSION_USER') AS session_user
FROM v$instance i
CROSS JOIN v$database d
""",
    "capabilities.rac_probe": """
SELECT COUNT(DISTINCT inst_id) AS instance_count
FROM gv$instance
""",
    "capabilities.xplan_probe": """
SELECT object_name, procedure_name
FROM all_procedures
WHERE object_name = 'DBMS_XPLAN'
  AND procedure_name = 'DISPLAY_CURSOR'
  AND ROWNUM = 1
""",
    "overview.database": """
SELECT
  dbid,
  name,
  db_unique_name,
  database_role,
  open_mode,
  log_mode,
  cdb,
  created,
  platform_name,
  force_logging,
  flashback_on
FROM v$database
""",
    "overview.version": """
SELECT banner
FROM v$version
WHERE banner LIKE 'Oracle Database%'
   OR banner LIKE 'Oracle AI Database%'
""",
    "overview.instances": """
SELECT
  inst_id,
  instance_number,
  instance_name,
  host_name,
  version,
  status,
  parallel        AS is_rac_parallel,
  thread#,
  archiver,
  logins,
  shutdown_pending,
  startup_time
FROM gv$instance
ORDER BY inst_id
""",
    "sessions.active": """
SELECT
  s.inst_id,
  s.sid,
  s.serial#,
  s.username,
  s.status,
  s.schemaname,
  s.osuser,
  s.machine,
  s.program,
  s.module,
  s.action,
  s.service_name,
  s.sql_id,
  s.sql_child_number,
  s.prev_sql_id,
  s.event,
  s.wait_class,
  s.state,
  s.seconds_in_wait,
  s.blocking_session_status,
  s.blocking_instance,
  s.blocking_session,
  s.final_blocking_instance,
  s.final_blocking_session,
  s.con_id,
  s.last_call_et,
  s.logon_time
FROM gv$session s
JOIN gv$instance i
  ON i.inst_id = s.inst_id
WHERE s.type = 'USER'
  AND s.status = 'ACTIVE'
  AND s.username IS NOT NULL
  AND (:instance_name IS NULL OR i.instance_name = :instance_name)
  AND (:username IS NULL OR s.username = :username)
  AND (:sql_id IS NULL OR s.sql_id = :sql_id)
  AND (:wait_class IS NULL OR s.wait_class = :wait_class)
ORDER BY s.seconds_in_wait DESC NULLS LAST, s.last_call_et DESC
FETCH FIRST :top_n ROWS ONLY
""",
    "sessions.active_with_sql": """
SELECT
  s.inst_id,
  s.sid,
  s.serial#,
  s.username,
  s.status,
  s.sql_id,
  s.sql_child_number,
  s.event,
  s.wait_class,
  s.state,
  s.seconds_in_wait,
  s.blocking_instance,
  s.blocking_session,
  s.module,
  s.machine,
  s.service_name,
  s.con_id,
  SUBSTR(st.sql_text, 1, 4000) AS sql_text
FROM gv$session s
JOIN gv$instance i
  ON i.inst_id = s.inst_id
LEFT JOIN gv$sqlstats st
  ON st.inst_id = s.inst_id
 AND st.sql_id = s.sql_id
WHERE s.type = 'USER'
  AND s.status = 'ACTIVE'
  AND s.username IS NOT NULL
  AND (:instance_name IS NULL OR i.instance_name = :instance_name)
  AND (:username IS NULL OR s.username = :username)
  AND (:sql_id IS NULL OR s.sql_id = :sql_id)
  AND (:wait_class IS NULL OR s.wait_class = :wait_class)
ORDER BY s.seconds_in_wait DESC NULLS LAST
FETCH FIRST :top_n ROWS ONLY
""",
    "sessions.wait_summary": """
SELECT
  s.wait_class,
  s.event,
  COUNT(*) AS session_count,
  ROUND(100 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_of_active
FROM gv$session s
JOIN gv$instance i
  ON i.inst_id = s.inst_id
WHERE s.type = 'USER'
  AND s.status = 'ACTIVE'
  AND s.username IS NOT NULL
  AND (:instance_name IS NULL OR i.instance_name = :instance_name)
GROUP BY s.wait_class, s.event
ORDER BY session_count DESC
FETCH FIRST :top_n ROWS ONLY
""",
    "sessions.blocking": """
SELECT
  blocked.inst_id            AS blocked_inst_id,
  blocked.sid                AS blocked_sid,
  blocked.serial#            AS blocked_serial,
  blocked.username           AS blocked_username,
  blocked.sql_id             AS blocked_sql_id,
  blocked.event              AS blocked_event,
  blocked.wait_class         AS blocked_wait_class,
  blocked.seconds_in_wait    AS blocked_seconds_in_wait,
  blocked.con_id             AS blocked_con_id,
  blocker.inst_id            AS blocker_inst_id,
  blocker.sid                AS blocker_sid,
  blocker.serial#            AS blocker_serial,
  blocker.username           AS blocker_username,
  blocker.status             AS blocker_status,
  blocker.sql_id             AS blocker_sql_id,
  blocker.event              AS blocker_event,
  blocker.module             AS blocker_module,
  blocker.machine            AS blocker_machine,
  blocked.final_blocking_instance,
  blocked.final_blocking_session
FROM gv$session blocked
JOIN gv$session blocker
  ON blocker.inst_id = blocked.blocking_instance
 AND blocker.sid     = blocked.blocking_session
JOIN gv$instance bi
  ON bi.inst_id = blocked.inst_id
WHERE blocked.blocking_session IS NOT NULL
  AND blocked.blocking_session_status = 'VALID'
  AND (:instance_name IS NULL OR bi.instance_name = :instance_name)
ORDER BY blocked.seconds_in_wait DESC NULLS LAST
FETCH FIRST :top_n ROWS ONLY
""",
    "sessions.root_blockers": """
SELECT
  s.inst_id,
  s.sid,
  s.serial#,
  s.username,
  s.status,
  s.sql_id,
  s.event,
  s.module,
  s.machine,
  s.con_id,
  COUNT(*) AS blocked_count
FROM gv$session s
JOIN gv$session b
  ON b.final_blocking_instance = s.inst_id
 AND b.final_blocking_session  = s.sid
WHERE b.blocking_session IS NOT NULL
GROUP BY
  s.inst_id, s.sid, s.serial#, s.username, s.status,
  s.sql_id, s.event, s.module, s.machine, s.con_id
ORDER BY blocked_count DESC
FETCH FIRST :top_n ROWS ONLY
""",
    "sessions.longops": """
SELECT
  l.inst_id,
  l.sid,
  l.serial#,
  l.opname,
  l.target,
  l.sofar,
  l.totalwork,
  l.units,
  CASE
    WHEN l.totalwork > 0 THEN ROUND(100 * l.sofar / l.totalwork, 2)
    ELSE NULL
  END AS percent_done,
  l.start_time,
  l.last_update_time,
  l.elapsed_seconds,
  l.time_remaining,
  l.message,
  l.sql_id,
  l.con_id
FROM gv$session_longops l
JOIN gv$instance i
  ON i.inst_id = l.inst_id
WHERE l.totalwork > 0
  AND l.sofar < l.totalwork
  AND l.elapsed_seconds >= :minimum_elapsed_seconds
  AND (:instance_name IS NULL OR i.instance_name = :instance_name)
ORDER BY l.elapsed_seconds DESC
FETCH FIRST :top_n ROWS ONLY
""",
    "top_sql.elapsed_time": """
SELECT
  st.inst_id,
  st.sql_id,
  st.plan_hash_value,
  st.executions,
  st.end_of_fetch_count,
  st.elapsed_time          AS elapsed_time_us,
  ROUND(st.elapsed_time / 1e6, 3) AS elapsed_time_sec,
  st.cpu_time              AS cpu_time_us,
  ROUND(st.cpu_time / 1e6, 3) AS cpu_time_sec,
  st.buffer_gets,
  st.disk_reads,
  st.direct_writes,
  st.rows_processed,
  st.parse_calls,
  st.version_count,
  st.sharable_mem,
  st.last_active_time,
  CASE WHEN :include_sql_text = 1
       THEN SUBSTR(st.sql_text, 1, 4000)
       ELSE NULL
  END AS sql_text
FROM gv$sqlstats st
JOIN gv$instance i
  ON i.inst_id = st.inst_id
WHERE st.executions > 0
  AND (:instance_name IS NULL OR i.instance_name = :instance_name)
ORDER BY st.elapsed_time DESC
FETCH FIRST :top_n ROWS ONLY
""",
    "top_sql.cpu_time": """
SELECT
  st.inst_id,
  st.sql_id,
  st.plan_hash_value,
  st.executions,
  st.end_of_fetch_count,
  st.elapsed_time          AS elapsed_time_us,
  ROUND(st.elapsed_time / 1e6, 3) AS elapsed_time_sec,
  st.cpu_time              AS cpu_time_us,
  ROUND(st.cpu_time / 1e6, 3) AS cpu_time_sec,
  st.buffer_gets,
  st.disk_reads,
  st.direct_writes,
  st.rows_processed,
  st.parse_calls,
  st.version_count,
  st.sharable_mem,
  st.last_active_time,
  CASE WHEN :include_sql_text = 1
       THEN SUBSTR(st.sql_text, 1, 4000)
       ELSE NULL
  END AS sql_text
FROM gv$sqlstats st
JOIN gv$instance i
  ON i.inst_id = st.inst_id
WHERE st.executions > 0
  AND (:instance_name IS NULL OR i.instance_name = :instance_name)
ORDER BY st.cpu_time DESC
FETCH FIRST :top_n ROWS ONLY
""",
    "top_sql.disk_reads": """
SELECT
  st.inst_id,
  st.sql_id,
  st.plan_hash_value,
  st.executions,
  st.end_of_fetch_count,
  st.elapsed_time          AS elapsed_time_us,
  ROUND(st.elapsed_time / 1e6, 3) AS elapsed_time_sec,
  st.cpu_time              AS cpu_time_us,
  ROUND(st.cpu_time / 1e6, 3) AS cpu_time_sec,
  st.buffer_gets,
  st.disk_reads,
  st.direct_writes,
  st.rows_processed,
  st.parse_calls,
  st.version_count,
  st.sharable_mem,
  st.last_active_time,
  CASE WHEN :include_sql_text = 1
       THEN SUBSTR(st.sql_text, 1, 4000)
       ELSE NULL
  END AS sql_text
FROM gv$sqlstats st
JOIN gv$instance i
  ON i.inst_id = st.inst_id
WHERE st.executions > 0
  AND (:instance_name IS NULL OR i.instance_name = :instance_name)
ORDER BY st.disk_reads DESC
FETCH FIRST :top_n ROWS ONLY
""",
    "top_sql.buffer_gets": """
SELECT
  st.inst_id,
  st.sql_id,
  st.plan_hash_value,
  st.executions,
  st.end_of_fetch_count,
  st.elapsed_time          AS elapsed_time_us,
  ROUND(st.elapsed_time / 1e6, 3) AS elapsed_time_sec,
  st.cpu_time              AS cpu_time_us,
  ROUND(st.cpu_time / 1e6, 3) AS cpu_time_sec,
  st.buffer_gets,
  st.disk_reads,
  st.direct_writes,
  st.rows_processed,
  st.parse_calls,
  st.version_count,
  st.sharable_mem,
  st.last_active_time,
  CASE WHEN :include_sql_text = 1
       THEN SUBSTR(st.sql_text, 1, 4000)
       ELSE NULL
  END AS sql_text
FROM gv$sqlstats st
JOIN gv$instance i
  ON i.inst_id = st.inst_id
WHERE st.executions > 0
  AND (:instance_name IS NULL OR i.instance_name = :instance_name)
ORDER BY st.buffer_gets DESC
FETCH FIRST :top_n ROWS ONLY
""",
    "top_sql.executions": """
SELECT
  st.inst_id,
  st.sql_id,
  st.plan_hash_value,
  st.executions,
  st.end_of_fetch_count,
  st.elapsed_time          AS elapsed_time_us,
  ROUND(st.elapsed_time / 1e6, 3) AS elapsed_time_sec,
  st.cpu_time              AS cpu_time_us,
  ROUND(st.cpu_time / 1e6, 3) AS cpu_time_sec,
  st.buffer_gets,
  st.disk_reads,
  st.direct_writes,
  st.rows_processed,
  st.parse_calls,
  st.version_count,
  st.sharable_mem,
  st.last_active_time,
  CASE WHEN :include_sql_text = 1
       THEN SUBSTR(st.sql_text, 1, 4000)
       ELSE NULL
  END AS sql_text
FROM gv$sqlstats st
JOIN gv$instance i
  ON i.inst_id = st.inst_id
WHERE st.executions > 0
  AND (:instance_name IS NULL OR i.instance_name = :instance_name)
ORDER BY st.executions DESC
FETCH FIRST :top_n ROWS ONLY
""",
    "sql_details.stats": """
SELECT
  st.inst_id,
  st.sql_id,
  st.plan_hash_value,
  st.executions,
  st.end_of_fetch_count,
  st.elapsed_time                     AS elapsed_time_us,
  ROUND(st.elapsed_time / 1e6, 3)     AS elapsed_time_sec,
  st.cpu_time                         AS cpu_time_us,
  ROUND(st.cpu_time / 1e6, 3)         AS cpu_time_sec,
  st.buffer_gets,
  st.disk_reads,
  st.direct_writes,
  st.rows_processed,
  st.parse_calls,
  st.application_wait_time            AS application_wait_time_us,
  st.concurrency_wait_time            AS concurrency_wait_time_us,
  st.cluster_wait_time                AS cluster_wait_time_us,
  st.user_io_wait_time                AS user_io_wait_time_us,
  st.plsql_exec_time                  AS plsql_exec_time_us,
  st.java_exec_time                   AS java_exec_time_us,
  st.version_count,
  st.loads,
  st.invalidations,
  st.last_active_time,
  SUBSTR(st.sql_text, 1, 4000)        AS sql_text
FROM gv$sqlstats st
JOIN gv$instance i
  ON i.inst_id = st.inst_id
WHERE st.sql_id = :sql_id
  AND (:instance_name IS NULL OR i.instance_name = :instance_name)
ORDER BY st.elapsed_time DESC
""",
    "sql_details.children": """
SELECT
  s.inst_id,
  s.sql_id,
  s.child_number,
  s.plan_hash_value,
  s.executions,
  s.elapsed_time AS elapsed_time_us,
  s.cpu_time     AS cpu_time_us,
  s.buffer_gets,
  s.disk_reads,
  s.rows_processed,
  s.last_active_time,
  s.is_obsolete,
  s.is_shareable
FROM gv$sql s
JOIN gv$instance i
  ON i.inst_id = s.inst_id
WHERE s.sql_id = :sql_id
  AND (:child_number IS NULL OR s.child_number = :child_number)
  AND (:instance_name IS NULL OR i.instance_name = :instance_name)
ORDER BY s.inst_id, s.child_number
""",
    "sql_details.sessions": """
SELECT
  s.inst_id,
  s.sid,
  s.serial#,
  s.username,
  s.status,
  s.sql_id,
  s.sql_child_number,
  s.event,
  s.wait_class,
  s.state,
  s.seconds_in_wait,
  s.blocking_instance,
  s.blocking_session,
  s.module,
  s.action,
  s.machine,
  s.program,
  s.service_name,
  s.last_call_et,
  s.con_id
FROM gv$session s
JOIN gv$instance i
  ON i.inst_id = s.inst_id
WHERE s.sql_id = :sql_id
  AND s.username IS NOT NULL
  AND (
        :include_inactive = 1
        OR s.status = 'ACTIVE'
      )
  AND (:instance_name IS NULL OR i.instance_name = :instance_name)
ORDER BY s.status, s.seconds_in_wait DESC NULLS LAST
FETCH FIRST :top_n ROWS ONLY
""",
    "resources.sga": """
SELECT
  name,
  value AS bytes,
  ROUND(value / 1024 / 1024, 2) AS mb
FROM v$sga
ORDER BY name
""",
    "resources.sgainfo": """
SELECT
  name,
  bytes,
  ROUND(bytes / 1024 / 1024, 2) AS mb,
  resizeable
FROM v$sgainfo
ORDER BY name
""",
    "resources.pga": """
SELECT
  name,
  value,
  unit
FROM v$pgastat
WHERE name IN (
  'aggregate PGA target parameter',
  'aggregate PGA auto target',
  'total PGA allocated',
  'total PGA inuse',
  'total freeable PGA memory',
  'maximum PGA allocated',
  'over allocation count',
  'cache hit percentage',
  'process count'
)
ORDER BY name
""",
    "resources.tablespaces": """
WITH alloc AS (
  SELECT
    tablespace_name,
    SUM(bytes) AS allocated_bytes,
    SUM(CASE WHEN autoextensible = 'YES' THEN maxbytes ELSE bytes END) AS max_bytes,
    COUNT(*) AS datafile_count
  FROM dba_data_files
  GROUP BY tablespace_name
),
free AS (
  SELECT
    tablespace_name,
    SUM(bytes) AS free_bytes
  FROM dba_free_space
  GROUP BY tablespace_name
)
SELECT
  t.tablespace_name,
  t.status,
  t.contents,
  t.extent_management,
  t.allocation_type,
  t.segment_space_management,
  NVL(a.allocated_bytes, 0) AS allocated_bytes,
  NVL(f.free_bytes, 0)      AS free_bytes,
  NVL(a.allocated_bytes, 0) - NVL(f.free_bytes, 0) AS used_bytes,
  CASE
    WHEN NVL(a.allocated_bytes, 0) = 0 THEN NULL
    ELSE ROUND(
      100 * (NVL(a.allocated_bytes, 0) - NVL(f.free_bytes, 0))
      / a.allocated_bytes,
      2
    )
  END AS used_percent,
  NVL(a.max_bytes, 0) AS max_bytes,
  a.datafile_count
FROM dba_tablespaces t
LEFT JOIN alloc a
  ON a.tablespace_name = t.tablespace_name
LEFT JOIN free f
  ON f.tablespace_name = t.tablespace_name
WHERE t.contents = 'PERMANENT'
  AND (:tablespace_name IS NULL OR t.tablespace_name = :tablespace_name)
  AND (
        :include_offline = 1
        OR t.status = 'ONLINE'
      )
ORDER BY used_percent DESC NULLS LAST, t.tablespace_name
FETCH FIRST :top_n ROWS ONLY
""",
    "resources.temp_usage": """
SELECT
  tf.tablespace_name,
  SUM(tf.bytes) AS allocated_bytes,
  SUM(CASE WHEN tf.autoextensible = 'YES' THEN tf.maxbytes ELSE tf.bytes END) AS max_bytes,
  NVL(SUM(tu.bytes_used), 0) AS used_bytes,
  CASE
    WHEN SUM(tf.bytes) = 0 THEN NULL
    ELSE ROUND(100 * NVL(SUM(tu.bytes_used), 0) / SUM(tf.bytes), 2)
  END AS used_percent
FROM dba_temp_files tf
LEFT JOIN v$temp_extent_pool tu
  ON tu.tablespace_name = tf.tablespace_name
 AND tu.file_id = tf.file_id
GROUP BY tf.tablespace_name
ORDER BY used_percent DESC NULLS LAST
""",
    "resources.temp_consumers": """
SELECT
  t.inst_id,
  t.username,
  t.session_addr,
  s.sid,
  s.serial#,
  t.sql_id,
  t.tablespace,
  t.segtype,
  t.blocks,
  t.blocks * NVL(ts.block_size, 8192) AS bytes,
  t.con_id
FROM gv$tempseg_usage t
LEFT JOIN gv$session s
  ON s.inst_id = t.inst_id
 AND s.saddr   = t.session_addr
LEFT JOIN dba_tablespaces ts
  ON ts.tablespace_name = t.tablespace
JOIN gv$instance i
  ON i.inst_id = t.inst_id
WHERE (:instance_name IS NULL OR i.instance_name = :instance_name)
ORDER BY t.blocks DESC
FETCH FIRST :top_n ROWS ONLY
""",
    "resources.undo_extents": """
SELECT
  tablespace_name,
  status,
  SUM(bytes) AS bytes,
  COUNT(*)   AS extent_count
FROM dba_undo_extents
GROUP BY tablespace_name, status
ORDER BY tablespace_name, status
""",
    "resources.undo_stat": """
SELECT
  TO_CHAR(begin_time, 'YYYY-MM-DD"T"HH24:MI:SS') AS begin_time,
  TO_CHAR(end_time,   'YYYY-MM-DD"T"HH24:MI:SS') AS end_time,
  undotsn,
  undoblks,
  txncount,
  maxquerylen,
  maxqueryid,
  maxconcurrency,
  unexpiredblks,
  expiredblks,
  tuned_undoretention,
  ssolderrcnt,
  nospaceerrcnt
FROM v$undostat
WHERE begin_time >= SYSDATE - (:lookback_minutes / 1440)
ORDER BY begin_time DESC
FETCH FIRST 60 ROWS ONLY
""",
    "resources.pdb_metric": """
SELECT
  r.con_id,
  c.name AS pdb_name,
  r.inst_id,
  r.begin_time,
  r.end_time,
  r.intsize_csec,
  r.cpu_consumed_time,
  r.cpu_wait_time,
  r.avg_running_sessions,
  r.avg_waiting_sessions,
  r.cpu_utilization_limit,
  r.avg_cpu_utilization,
  r.iops,
  r.iombps,
  r.avg_io_throttle,
  r.avg_parallel_stmts,
  r.avg_active_parallel_stmts
FROM gv$rsrcpdbmetric r
LEFT JOIN v$containers c
  ON c.con_id = r.con_id
WHERE (:con_id IS NULL OR r.con_id = :con_id)
  AND (:pdb_name IS NULL OR c.name = :pdb_name)
ORDER BY r.inst_id, r.con_id
""",
}

TOP_SQL_ORDER_BY = {
    "elapsed_time": "top_sql.elapsed_time",
    "cpu_time": "top_sql.cpu_time",
    "disk_reads": "top_sql.disk_reads",
    "buffer_gets": "top_sql.buffer_gets",
    "executions": "top_sql.executions",
}

PLAN_FORMATS = {
    "BASIC": "BASIC",
    "TYPICAL": "TYPICAL",
    "ALL": "ALL",
    "ALLSTATS LAST": "ALLSTATS LAST",
}

CAPABILITY_VIEWS = [
    "v$session",
    "gv$session",
    "v$sqlstats",
    "gv$sqlstats",
    "v$sql",
    "gv$sql",
    "gv$session_longops",
    "v$sga",
    "v$sgainfo",
    "v$pgastat",
    "gv$tempseg_usage",
    "v$temp_extent_pool",
    "v$undostat",
    "gv$rsrcpdbmetric",
    "dba_tablespaces",
    "dba_data_files",
    "dba_temp_files",
    "dba_free_space",
    "dba_undo_extents",
]


def get_query(query_id: str) -> str:
    try:
        return QUERIES[query_id]
    except KeyError as exc:
        raise KeyError(f"Unknown query_id: {query_id}") from exc
