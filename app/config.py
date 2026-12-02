from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OBD_", env_file=".env", extra="ignore")

    service_name: str = "oracle_basic_diagnostic"
    host: str = "127.0.0.1"
    port: int = 8000
    mcp_path: str = "/mcp"

    query_timeout_sec: int = 60
    tool_soft_budget_sec: int = 70

    default_top_n_sessions: int = 100
    max_top_n_sessions: int = 500
    default_top_n_sql: int = 20
    max_top_n_sql: int = 100
    default_top_n_tablespaces: int = 50
    max_top_n_tablespaces: int = 200
    default_top_n_temp: int = 50
    max_top_n_temp: int = 200
    default_top_n_longops: int = 50
    max_top_n_longops: int = 200
    default_longops_min_elapsed_sec: int = 30
    default_undo_lookback_minutes: int = 60
    max_undo_lookback_minutes: int = 1440

    sql_text_max_chars: int = 4000
    pool_cache_enabled: bool = False
    thick_mode: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
