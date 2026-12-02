# Oracle Basic Diagnostic MCP (v0.3)

FastMCP-сервис с предопределёнными read-only диагностическими методами для Oracle Database.

Агент передаёт на каждый вызов:

- `connection_string`
- `username`
- `password`

Каждый SQL выполняется с `call_timeout = 60s`.

Спека: [`docs/ORACLE_BASIC_DIAGNOSTIC_MCP_Spec_v0.3.md`](docs/ORACLE_BASIC_DIAGNOSTIC_MCP_Spec_v0.3.md)

## Tools

1. `get_diagnostic_capabilities`
2. `get_db_overview`
3. `get_session_snapshot`
4. `get_top_sql`
5. `get_sql_details`
6. `get_resource_snapshot`
7. `get_service_version` (служебный)

## Install

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Run

```bash
export OBD_HOST=0.0.0.0
export OBD_PORT=8000
export OBD_QUERY_TIMEOUT_SEC=60
python -m app.main
```

MCP endpoint: `http://127.0.0.1:8000/mcp`

Health:
- `GET /health/live` — process alive
- `GET /health/ready` — config loaded (no Oracle probe; credentials are per tool call)
- `GET /version` — service version

## Example tool arguments

```json
{
  "connection_string": "dbhost.example.com:1521/ORCLPDB1",
  "username": "diag_ro",
  "password": "***",
  "top_n": 20,
  "order_by": "elapsed_time"
}
```

## Tests

```bash
pytest -q
```

## Local Oracle via Docker

```bash
docker compose up -d
# wait until healthy: docker inspect -f '{{.State.Health.Status}}' oracle-basic-diag-db

cp .env.example .env   # defaults already match compose lab:
# ORACLE_CONNECTION_STRING=localhost:1521/FREEPDB1
# ORACLE_USERNAME=diag_ro
# ORACLE_PASSWORD=DiagRo123

source .venv/bin/activate
python scripts/smoke_oracle.py
python scripts/smoke_oracle.py --tool get_sql_details --sql-id <13_char_sql_id>
```

Init grants: `docker/oracle/init/01_grants_diag_ro.sql`.  
MCP-сервер credentials из `.env` сам не читает — их передаёт агент в каждый tool call.

## Notes

- Только SQL из registry; произвольный SQL не поддерживается.
- Password не должен попадать в логи/ответы об ошибках.
- `GV$SQLSTATS` counters — накопленные, не rate за интервал.
- Sessions/blockers — current snapshot.
