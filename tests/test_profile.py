from klash import db
from klash.profile import compute_profile


def _insert_fill(conn, order_id, ticker, outcome_side, count, price_cents):
    conn.execute(
        "INSERT INTO fills (order_id, market_ticker, outcome_side, count, price_cents, filled_at) "
        "VALUES (?, ?, ?, ?, ?, '2026-01-01T00:00:00Z')",
        (order_id, ticker, outcome_side, count, price_cents),
    )
    conn.commit()


def test_compute_profile_empty_db():
    conn = db.init_db(":memory:")
    profile = compute_profile(conn)
    assert profile.total_fills == 0
    assert "No trading history" in profile.as_prompt_context()


def test_compute_profile_aggregates_fills():
    conn = db.init_db(":memory:")
    _insert_fill(conn, "o1", "FED-24DEC-A", "yes", 10, 60)
    _insert_fill(conn, "o2", "FED-24DEC-B", "no", 20, 40)
    _insert_fill(conn, "o3", "INX-24DEC-C", "yes", 5, 90)  # longshot
    _insert_fill(conn, "o4", "INX-24DEC-D", "yes", 5, 50)  # midrange

    profile = compute_profile(conn)

    assert profile.total_fills == 4
    assert profile.yes_fraction == 0.75
    assert profile.avg_count == (10 + 20 + 5 + 5) / 4
    assert profile.avg_price_cents == (60 + 40 + 90 + 50) / 4
    assert profile.longshot_fraction == 0.25  # only the 90c fill
    assert profile.midrange_fraction == 0.75  # 60c, 40c, and 50c fills fall in 40-60

    assert set(profile.by_category.keys()) == {"FED", "INX"}
    assert profile.by_category["FED"]["count"] == 2
    assert profile.by_category["INX"]["count"] == 2

    context = profile.as_prompt_context()
    assert "4 historical fills" in context
    assert "FED" in context and "INX" in context


def test_ignores_duplicate_order_id():
    conn = db.init_db(":memory:")
    _insert_fill(conn, "dup", "FED-24DEC-A", "yes", 10, 60)
    conn.execute(
        "INSERT OR IGNORE INTO fills (order_id, market_ticker, outcome_side, count, price_cents, filled_at) "
        "VALUES ('dup', 'FED-24DEC-A', 'yes', 10, 60, '2026-01-01T00:00:00Z')"
    )
    conn.commit()
    profile = compute_profile(conn)
    assert profile.total_fills == 1
