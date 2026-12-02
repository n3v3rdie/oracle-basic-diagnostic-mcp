# ORACLE BASIC DIAGNOSTIC MCP — Technical Specification

**Project:** AI DBA Troubleshooter  
**Component:** ORACLE BASIC DIAGNOSTIC MCP  
**Version:** 0.3 (draft)  
**Implementation:** Python + FastMCP + python-oracledb  
**Primary consumer:** Oracle Investigator sub-agent  
**Supersedes:** connection/routing model of v0.2 for this prototype track

## 1. Purpose

ORACLE BASIC DIAGNOSTIC MCP предоставляет Oracle Investigator каталог заранее определённых read-only методов для оперативной диагностики Oracle Database.

Сервис помогает ответить:
- в каком состоянии БД и инстансы;
- какие сессии активны, чего ждут, есть ли блокировки;
- какие SQL создают наибольшую нагрузку и каков их план;
- как используются память, tablespace, TEMP, UNDO и PDB resources.

**Принцип:** LLM выбирает готовый tool и интерпретирует результат, но не формирует SQL. Каждый tool выполняет только предопределённые SQL-шаблоны из registry.

Произвольный SQL — зона ответственности отдельного **ORACLE SQL MCP**.

## 2. Decisions for v0.3

| Тема | Решение |
|---|---|
| Подключение | Агент передаёт `connection_string` + `username` + `password` на каждый tool call |
| Trusted registry `dbname`/`hostname` | Не используется в v0.3 |
| Стек | FastMCP (Streamable HTTP) + python-oracledb Thin mode |
| Каталог tools | 6 укрупнённых tools (метрики сгруппированы по секциям) |
| Query timeout | **60 секунд** на каждый SQL |
| Режим | Read-only, no `execute_sql` |

## 3. Architecture

```mermaid
flowchart LR
  Agent[OracleInvestigator] -->|conn_str user password| MCP[FastMCP_OracleBasicDiag]
  MCP --> Conn[ConnectionFactory]
  Conn --> Ora[(OracleDB)]
  MCP --> Q[QueryRegistry]
  Q --> Ora
  MCP -->|JSON envelope| Agent
```

1. Агент вызывает tool и передаёт credentials + параметры.
2. Сервис создаёт соединение (или берёт из short-lived pool cache по hash DSN+user).
3. Для каждой секции tool выполняется SQL из registry с binds и `call_timeout=60s`.
4. Результат нормализуется в единый envelope; password не логируется и не возвращается.
5. Если одна секция упала — статус `partial`, остальные секции сохраняются.

## 4. Connection model

### 4.1. Required credentials on every tool

```text
connection_string: str   # Easy Connect / connect descriptor, e.g. host:1521/service
username: str
password: str
```

MCP **не** принимает произвольный SQL, wallet path как отдельный секретный канал от LLM сверх connection_string, и не хранит пароль после завершения вызова дольше, чем нужно для connection lifecycle.

### 4.2. Driver settings

- Library: `python-oracledb`
- Default mode: Thin
- На каждое соединение / pool: `call_timeout = 60000` (ms)
- Acquire/connect failures → `DATABASE_UNAVAILABLE` / `CONNECTION_TIMEOUT`
- Query exceeded call timeout → `QUERY_TIMEOUT`

### 4.3. Pool cache (optional but recommended)

- Key: hash(`connection_string` + `username` + password material) — password never logged
- TTL / max pools / max connections — конфигурация сервиса
- Eviction при idle; безопасное закрытие при shutdown

## 5. Transport and service surface

- Protocol: MCP
- Framework: **FastMCP**
- Transport: Streamable HTTP
- Endpoint: `/mcp` (или эквивалент FastMCP HTTP app)

Optional HTTP helpers (если монтируется рядом):

| Endpoint | Purpose |
|---|---|
| `GET /health/live` | process alive |
| `GET /health/ready` | config loaded |
| `GET /version` | service version |

Health endpoints не раскрывают DSN, username, password, SQL.

## 6. Common rules

### 6.1. Common optional parameters

В зависимости от tool:
- `instance_name` — filter для RAC
- `pdb_name` / `con_id` — filter контейнера, если view отдаёт `con_id`
- `top_n` — server-capped
- `sql_id` — required для `get_sql_details`
- `order_by` — allowlist only
- `include_sql_text` — default `false`
- `sections` — allowlist подмножества секций внутри multi-section tool
- `investigation_id`, `request_id` — correlation

### 6.2. Limits (defaults)

| Limit | Value |
|---|---:|
| Query / call timeout | 60s |
| Tool soft budget | 70s |
| Max active sessions rows | 200 (hard max 500) |
| Max blocking rows | 200 (hard max 500) |
| Max top SQL | 20 (hard max 100) |
| Max tablespaces | 50 (hard max 200) |
| Max TEMP consumers | 50 (hard max 200) |
| Max longops | 50 (hard max 200) |
| Max concurrent queries / process | 16 |

### 6.3. Response envelope

```json
{
  "status": "ok",
  "database": {
    "dbid": 1234567890,
    "name": "ORCL",
    "db_unique_name": "ORCL",
    "cdb": true,
    "version": "19.0.0.0.0",
    "connected_as": "diag_ro"
  },
  "target": {
    "instance_name": null,
    "pdb_name": null,
    "con_id": null
  },
  "source": {
    "service": "oracle_basic_diagnostic",
    "tool": "get_session_snapshot",
    "views": ["GV$SESSION", "GV$SESSION_LONGOPS"]
  },
  "observed_at": "2026-12-01T14:20:00Z",
  "data": {},
  "data_quality": {
    "status": "complete",
    "section_status": {
      "active_sessions": "ok",
      "wait_summary": "ok",
      "blocking": "ok",
      "longops": "no_data"
    },
    "warnings": [],
    "limitations": []
  },
  "meta": {
    "request_id": "<id>",
    "investigation_id": "<id>",
    "execution_ms": 420,
    "row_count": 37,
    "truncated": false
  },
  "error": null
}
```

`status`: `ok` | `partial` | `no_data` | `unsupported` | `error`

Recommended `error_code`:
- `INVALID_PARAMETER`
- `DATABASE_UNAVAILABLE`
- `CONNECTION_TIMEOUT`
- `QUERY_TIMEOUT`
- `INSUFFICIENT_PRIVILEGES`
- `UNSUPPORTED_CAPABILITY`
- `FEATURE_DISABLED`
- `NO_DATA`
- `PARTIAL_DATA`

Errors must not include password or full credentialized DSN.

### 6.4. Semantics

1. Sessions / waits / blockers / TEMP consumers / longops = **current snapshot**.
2. SQL stats = **cumulative cursor counters**, not a wall-clock interval.
3. Return Oracle time units explicitly: `*_us` raw + `*_sec` normalized where useful.
4. Storage: separate `allocated_bytes`, `used_bytes`, `free_bytes`, `max_bytes`; document `used_percent`.
5. RAC: prefer `GV$` and always return `inst_id` when present.
6. Missing privilege / unsupported view → section `unsupported` or `error` with code, not silent empty success.

## 7. Tool catalog (MVP = 6)

Все tools: required `connection_string`, `username`, `password`.

| Tool | Sections |
|---|---|
| `get_diagnostic_capabilities` | identity probes, view/package availability |
| `get_db_overview` | database, instances |
| `get_session_snapshot` | active_sessions, wait_summary, blocking, longops |
| `get_top_sql` | top_sql |
| `get_sql_details` | sql_statistics, sql_plan, sql_sessions |
| `get_resource_snapshot` | memory, tablespaces, temp, undo, pdb_resource |

---

## 8. Tool specifications and SQL

Общие соглашения для SQL ниже:
- bind variables через `:name`;
- `order_by` / format / section names **не** конкатенируются из произвольной строки LLM — только server allowlist → фиксированный SQL variant;
- для non-RAC допускается тот же SQL по `GV$` (обычно одна строка инстанса) либо fallback template на `V$` при `UNSUPPORTED`/`ORA-`;
- `FETCH FIRST :top_n ROWS ONLY` предпочтителен на 12c+;
- SQL text обрезать на стороне SQL (`SUBSTR`) и повторно лимитировать в сервисе.

### 8.1. `get_diagnostic_capabilities`

**Purpose:** определить версию/топологию и какие секции доступны.

**Input:** credentials; optional `sections`.

**Output `data`:**
- `version`, `banner`
- `database_role`, `cdb`, `con_id`, `con_name`
- `rac` (boolean heuristic)
- `available_sections` / `missing_privileges`

#### SQL: version / identity

```sql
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
```

#### SQL: RAC probe

```sql
SELECT COUNT(DISTINCT inst_id) AS instance_count
FROM gv$instance
```

#### SQL: object privilege probe (repeat per required object)

```sql
SELECT
  table_name,
  privilege
FROM user_tab_privs
WHERE table_name IN (
  'V_$SESSION', 'GV_$SESSION', 'V_$SQLSTATS', 'GV_$SQLSTATS',
  'V_$SQL', 'GV_$SQL', 'V_$SESSION_LONGOPS', 'GV_$SESSION_LONGOPS',
  'V_$SGA', 'V_$SGAINFO', 'V_$PGASTAT', 'V_$TEMPSEG_USAGE',
  'V_$UNDOSTAT', 'V_$RSRCPDBMETRIC', 'GV_$RSRCPDBMETRIC',
  'DBA_TABLESPACES', 'DBA_DATA_FILES', 'DBA_TEMP_FILES',
  'DBA_FREE_SPACE', 'DBA_UNDO_EXTENTS'
)
UNION ALL
SELECT table_name, privilege
FROM user_tab_privs
WHERE table_name LIKE 'V_$%'
   OR table_name LIKE 'GV_$%'
```

Практическая реализация capabilities: пробовать лёгкий `SELECT 1 FROM <view> WHERE ROWNUM = 1` для ключевых views и фиксировать `ok` / `INSUFFICIENT_PRIVILEGES` / `UNSUPPORTED_CAPABILITY`.

#### SQL: DBMS_XPLAN availability probe

```sql
SELECT object_name, procedure_name
FROM all_procedures
WHERE object_name = 'DBMS_XPLAN'
  AND procedure_name = 'DISPLAY_CURSOR'
  AND ROWNUM = 1
```

---

### 8.2. `get_db_overview`

**Purpose:** identity БД + статус инстансов.

**Sections:** `database`, `instances`

#### SQL: database

```sql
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
```

#### SQL: version banner

```sql
SELECT banner
FROM v$version
WHERE banner LIKE 'Oracle Database%'
   OR banner LIKE 'Oracle AI Database%'
```

#### SQL: instances

```sql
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
```

---

### 8.3. `get_session_snapshot`

**Purpose:** текущая картина сессий, ожиданий, блокировок и longops.

**Input extras:**
- `top_n` (default 100, max 500)
- `instance_name` optional
- `username` optional
- `sql_id` optional
- `wait_class` optional
- `include_sql_text` default false
- `sections` allowlist: `active_sessions`, `wait_summary`, `blocking`, `longops`

#### SQL: active_sessions

```sql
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
```

Optional SQL text join (only if `include_sql_text=true`):

```sql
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
```

#### SQL: wait_summary

```sql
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
```

#### SQL: blocking

```sql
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
```

Root blockers helper (optional second query for chain roots):

```sql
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
```

#### SQL: longops

```sql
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
```

Default `:minimum_elapsed_seconds = 30`.

---

### 8.4. `get_top_sql`

**Purpose:** найти наиболее ресурсоёмкие SQL в cursor cache.

**Input extras:**
- `order_by` allowlist: `elapsed_time` | `cpu_time` | `disk_reads` | `buffer_gets` | `executions`
- `top_n` default 20, max 100
- `include_sql_text` default false
- `instance_name` optional

**Semantics:** cumulative counters from `GV$SQLSTATS`.

Реализация `order_by`: пять фиксированных SQL-variant в registry (не string concat).

#### SQL variant: order by elapsed_time

```sql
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
```

#### SQL variant: order by cpu_time

Тот же SELECT, `ORDER BY st.cpu_time DESC`.

#### SQL variant: order by disk_reads

Тот же SELECT, `ORDER BY st.disk_reads DESC`.

#### SQL variant: order by buffer_gets

Тот же SELECT, `ORDER BY st.buffer_gets DESC`.

#### SQL variant: order by executions

Тот же SELECT, `ORDER BY st.executions DESC`.

`:include_sql_text` передавать как `0/1` bind.

---

### 8.5. `get_sql_details`

**Purpose:** углубление по конкретному `sql_id`.

**Input extras:**
- `sql_id` **required**, format `^[a-z0-9]{13}$`
- `child_number` optional
- `plan_format` allowlist: `BASIC` | `TYPICAL` | `ALL` | `ALLSTATS LAST`
- `include_inactive` default false
- `top_n` for sessions
- `sections`: `sql_statistics`, `sql_plan`, `sql_sessions`

#### SQL: sql_statistics

```sql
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
```

> Note: `FIRST_LOAD_TIME` отсутствует в `GV$SQLSTATS` (есть в `GV$SQL`); для aggregates используем `LAST_ACTIVE_TIME`.

Child-level detail (optional, if `child_number` provided or always as extra section):

```sql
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
```

#### SQL: sql_plan

План через фиксированный вызов `DBMS_XPLAN.DISPLAY_CURSOR`.  
Сервис выбирает один из allowlist format templates.

Example for `TYPICAL` and optional child:

```sql
SELECT *
FROM TABLE(
  DBMS_XPLAN.DISPLAY_CURSOR(
    :sql_id,
    :child_number,   -- may be NULL
    'TYPICAL'
  )
)
```

Variants (format string is **server constant**, not user concat beyond allowlist mapping):
- `'BASIC'`
- `'TYPICAL'`
- `'ALL'`
- `'ALLSTATS LAST'`

Если cursor отсутствует — `no_data` + limitation `cursor_not_in_cache`.

#### SQL: sql_sessions

```sql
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
```

---

### 8.6. `get_resource_snapshot`

**Purpose:** память, tablespace, TEMP, UNDO, PDB resource metrics.

**Sections allowlist:** `memory`, `tablespaces`, `temp`, `undo`, `pdb_resource`

#### SQL: memory — SGA

```sql
SELECT
  name,
  value AS bytes,
  ROUND(value / 1024 / 1024, 2) AS mb
FROM v$sga
ORDER BY name
```

```sql
SELECT
  name,
  bytes,
  ROUND(bytes / 1024 / 1024, 2) AS mb,
  resizeable
FROM v$sgainfo
ORDER BY name
```

#### SQL: memory — PGA

```sql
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
```

#### SQL: tablespaces

`used_percent` formula:

\[
used\_percent = 100 \times used\_bytes / NULLIF(allocated\_bytes, 0)
\]

`max_bytes` отражает потенциальный autoextend ceiling и **не** равен уже выделенному `allocated_bytes`.

```sql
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
```

#### SQL: temp — tablespace usage

```sql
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
```

Fallback, если `V$TEMP_EXTENT_POOL` недоступен — считать allocated из `DBA_TEMP_FILES` и consumers отдельно; в `limitations` указать incomplete TEMP percent.

#### SQL: temp — consumers

```sql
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
```

#### SQL: undo

```sql
SELECT
  tablespace_name,
  status,
  SUM(bytes) AS bytes,
  COUNT(*)   AS extent_count
FROM dba_undo_extents
GROUP BY tablespace_name, status
ORDER BY tablespace_name, status
```

```sql
SELECT
  TO_CHAR(begin_time, 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS begin_time,
  TO_CHAR(end_time,   'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS end_time,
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
```

Default `:lookback_minutes = 60`, max 1440.

#### SQL: pdb_resource

```sql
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
```

Если view отсутствует / non-CDB — section `unsupported` с понятным limitation. Не путать live snapshot с history (`V$RSRCPDBMETRIC_HISTORY` → ClickHouse MCP).

---

## 9. Query registry rules

1. Каждый SQL имеет стабильный `query_id`, например `session.active.v1`.
2. Только bind variables для пользовательских значений.
3. Динамический выбор только через server allowlist:
   - `order_by` → fixed SQL variant
   - `plan_format` → fixed format constant
   - `sections` → include/skip predefined queries
4. Не возвращать SQL текст шаблонов агенту в нормальном ответе.
5. Не писать password / полный credential DSN в application logs.
6. Для каждой секции фиксировать `query_id`, elapsed_ms, oracle_error (если есть).

## 10. Security

- Ожидается read-only Oracle account на стороне клиента.
- Сервис запрещает DML/DDL/DCL и любой tool вида `execute_sql`.
- Credentials: in-memory only; redact in logs, traces, exceptions.
- SQL text / machine / osuser могут маскироваться policy-флагом.
- Service-to-service auth на `/mcp` (mTLS или gateway token) рекомендуется даже в prototype.

## 11. Errors and resilience

Обрабатывать:
- listener/service down;
- invalid credentials;
- missing grants on individual views;
- PDB closed / unavailable;
- RAC instance unreachable for part of `GV$`;
- call timeout 60s;
- cursor aged out for plan;
- empty snapshots (`no_data`).

Retry:
- limited retries only for transient network errors;
- no auto-retry for privileges / invalid parameters / unsupported capability;
- preserve `request_id` / `investigation_id`.

## 12. Observability

Per call log fields:
- tool name, section/query_id
- request/investigation id
- username (not password), redacted connection host/service if parseable
- status, error_code, oracle_error
- execution_ms, row_count, truncated

Service metrics:
- calls per tool/section
- latency p50/p95/p99
- timeouts / connection errors
- partial/unsupported/no_data rates

## 13. Project layout

```text
oracle_basic_diagnostic_mcp/
  pyproject.toml
  app/
    main.py                 # FastMCP server
    config.py               # QUERY_TIMEOUT_SEC=60, limits
    models/
      common.py             # envelope
      tools.py              # per-tool input models
    connection.py           # connect + call_timeout + pool cache
    query_registry.py
    services/
      diagnostics.py
      capabilities.py
    queries/
      capabilities.sql.md   # or .sql resources
      overview.sql
      sessions.sql
      top_sql.sql
      sql_details.sql
      resources.sql
    security/
      redact.py
  tests/
```

## 14. Implementation plan

1. Scaffold FastMCP app + settings + envelope + redaction.
2. Connection helper with `call_timeout=60s`.
3. Implement tools in order:
   1. `get_db_overview`
   2. `get_diagnostic_capabilities`
   3. `get_session_snapshot`
   4. `get_top_sql`
   5. `get_sql_details`
   6. `get_resource_snapshot`
4. Unit tests: allowlists, binds, redaction, section partial behavior.
5. Integration tests against available Oracle lab DB.
6. README with example tool call and required grants.

## 15. Suggested grants (read-only)

Минимальный ориентир (уточняется под fleet):

```text
SELECT on V_$DATABASE, V_$VERSION, V_$INSTANCE, GV_$INSTANCE
SELECT on V_$SESSION, GV_$SESSION
SELECT on V_$SQLSTATS, GV_$SQLSTATS, V_$SQL, GV_$SQL
SELECT on V_$SESSION_LONGOPS, GV_$SESSION_LONGOPS
SELECT on V_$SGA, V_$SGAINFO, V_$PGASTAT
SELECT on V_$TEMPSEG_USAGE, GV_$TEMPSEG_USAGE, V_$TEMP_EXTENT_POOL
SELECT on V_$UNDOSTAT, V_$RSRCPDBMETRIC, GV_$RSRCPDBMETRIC, V_$CONTAINERS
SELECT on DBA_TABLESPACES, DBA_DATA_FILES, DBA_TEMP_FILES, DBA_FREE_SPACE, DBA_UNDO_EXTENTS
EXECUTE on DBMS_XPLAN   -- или более узко, если применимо политикой
```

Предпочитать прямые grants на `V_$` / `GV_$` объекты вместо широких ролей.

## 16. Out of scope for v0.3 MVP

- AWR/ASH historical SQL (`Diagnostics Pack`, feature-gated later)
- datafile I/O cumulative stats as separate deep dive
- trusted APEX connection registry routing
- arbitrary SQL execution
- remediation / DDL / ALTER SYSTEM

## 17. References

- FastMCP documentation
- python-oracledb AsyncConnection / Connection call_timeout
- Oracle Database Reference: `GV$SESSION`, `GV$SQLSTATS`, `V$UNDOSTAT`, `V$RSRCPDBMETRIC`
- Oracle `DBMS_XPLAN.DISPLAY_CURSOR`
- Prior draft: `ORACLE_BASIC_DIAGNOSTIC_MCP_Spec_v0.2.md`

---

**Итог:** v0.3 — FastMCP read-only diagnostic MCP с credentials-from-agent, 6 укрупнёнными tools и явными SQL-шаблонами. Каждый запрос к БД ограничен timeout 60s; LLM интерпретирует результаты, но не сочиняет SQL для этого сервиса.
