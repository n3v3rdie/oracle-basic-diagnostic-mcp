from app.queries.sql_templates import CAPABILITY_VIEWS, TOP_SQL_ORDER_BY, get_query


def test_all_top_sql_variants_exist():
    for query_id in TOP_SQL_ORDER_BY.values():
        sql = get_query(query_id)
        lowered = sql.lower()
        assert "from gv$sqlstats" in lowered
        assert "fetch first :top_n rows only" in lowered


def test_capability_views_are_safe_identifiers():
    for view in CAPABILITY_VIEWS:
        assert " " not in view
        assert ";" not in view
        assert view == view.lower()


def test_unknown_query_raises():
    try:
        get_query("does.not.exist")
        assert False, "expected KeyError"
    except KeyError:
        pass
