import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import anthropic
import click

from klash import agency, db, profile as profile_mod
from klash.agent.analyst import analyze_market
from klash.config import load_config
from klash.kalshi_client import KalshiClient

ENV_PATH = Path(".env")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@click.group()
def cli():
    """klash — an agentic Kalshi research assistant that only ever suggests.

    You decide every trade. See `klash agency show` for the current agency
    level; nothing in this tool auto-executes."""


@cli.command()
def init():
    """Set up credentials and the local database."""
    click.echo("Setting up klash. Values are stored in ./.env (gitignored).\n")

    kalshi_env = click.prompt("Kalshi environment", default="demo", type=click.Choice(["demo", "prod"]))
    if kalshi_env == "prod":
        click.confirm(
            "You selected PROD (real money). Are you sure?", abort=True
        )
    key_id = click.prompt("Kalshi API key ID")
    key_path = click.prompt("Path to Kalshi RSA private key file")
    anthropic_key = click.prompt("Anthropic API key", hide_input=True)
    db_path = click.prompt("Local database path", default="./klash.db")

    ENV_PATH.write_text(
        f"KALSHI_ENV={kalshi_env}\n"
        f"KALSHI_KEY_ID={key_id}\n"
        f"KALSHI_PRIVATE_KEY_PATH={key_path}\n"
        f"ANTHROPIC_API_KEY={anthropic_key}\n"
        f"KLASH_DB_PATH={db_path}\n"
    )

    db.init_db(db_path)
    click.echo(f"\nWrote {ENV_PATH} and initialized {db_path}.")
    click.echo("Agency level is 0 (suggest-only). Run `klash sync` next.")


@cli.command()
def sync():
    """Pull balance, positions, and fills from Kalshi into the local DB.

    This is how klash learns your betting history — no manual logging."""
    config = load_config(ENV_PATH)
    client = KalshiClient(config)
    conn = db.connect(config.db_path)

    balance = client.get_balance()
    click.echo(f"Balance: ${balance.get('balance', 0) / 100:.2f}")

    fill_count = 0
    cursor = None
    while True:
        page = client.get_fills(cursor=cursor)
        fills = page.get("fills", [])
        for fill in fills:
            order_id = fill.get("order_id") or fill.get("fill_id")
            ticker = fill.get("ticker") or fill.get("market_ticker")
            outcome_side = fill.get("outcome_side")
            count = round(float(fill.get("count_fp", fill.get("count", 0))))
            price_dollars = (
                fill.get("yes_price_dollars")
                if outcome_side == "yes"
                else fill.get("no_price_dollars")
            )
            price_cents = round(float(price_dollars) * 100) if price_dollars is not None else 0
            filled_at = fill.get("created_time", _now())
            if not order_id or not ticker or outcome_side not in ("yes", "no"):
                continue
            conn.execute(
                "INSERT OR IGNORE INTO fills "
                "(order_id, market_ticker, outcome_side, count, price_cents, filled_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (order_id, ticker, outcome_side, count, price_cents, filled_at),
            )
            fill_count += 1
        conn.commit()
        cursor = page.get("cursor")
        if not cursor or not fills:
            break

    click.echo(f"Synced {fill_count} fills.")


@cli.command()
@click.option("--series", "series_ticker", default=None, help="Filter to a Kalshi series ticker.")
@click.option("--limit", default=10, help="Max markets to analyze.")
def scan(series_ticker, limit):
    """Analyze open markets and print suggestions. Places no orders."""
    config = load_config(ENV_PATH)
    kalshi = KalshiClient(config)
    conn = db.connect(config.db_path)
    claude = anthropic.Anthropic(api_key=config.anthropic_api_key)

    trader_profile = profile_mod.compute_profile(conn)

    page = kalshi.get_markets(status="open", series_ticker=series_ticker, limit=limit)
    markets = page.get("markets", [])[:limit]
    if not markets:
        click.echo("No open markets found.")
        return

    for market in markets:
        ticker = market.get("ticker", "UNKNOWN")
        snapshot_json = json.dumps(market, default=str)
        click.echo(f"\nAnalyzing {ticker}...")
        suggestion, raw_response = analyze_market(claude, snapshot_json, trader_profile)

        conn.execute(
            "INSERT INTO suggestions "
            "(market_ticker, created_at, snapshot_json, thesis, suggested_side, "
            "suggested_size, confidence, raw_response) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ticker,
                _now(),
                snapshot_json,
                suggestion["view"],
                suggestion["suggested_side"],
                suggestion["suggested_max_contracts"],
                suggestion["confidence"],
                raw_response,
            ),
        )
        conn.commit()

        click.echo(f"  View: {suggestion['view']}")
        click.echo(f"  Confidence: {suggestion['confidence']}")
        click.echo(f"  Suggested side: {suggestion['suggested_side']} (max {suggestion['suggested_max_contracts']} contracts)")
        click.echo(f"  Reasoning: {suggestion['reasoning']}")
        click.echo(f"  Risks: {suggestion['risk_notes']}")


@cli.command()
@click.option("--limit", default=20)
def suggestions(limit):
    """List recently stored suggestions."""
    config = load_config(ENV_PATH)
    conn = db.connect(config.db_path)
    rows = conn.execute(
        "SELECT market_ticker, created_at, suggested_side, confidence, thesis "
        "FROM suggestions ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    if not rows:
        click.echo("No suggestions yet — run `klash scan`.")
        return
    for r in rows:
        click.echo(
            f"[{r['created_at']}] {r['market_ticker']} — {r['suggested_side']} "
            f"({r['confidence']}%): {r['thesis']}"
        )


@cli.command(name="profile")
def profile_cmd():
    """Show the trading profile klash has learned from your synced history."""
    config = load_config(ENV_PATH)
    conn = db.connect(config.db_path)
    trader_profile = profile_mod.compute_profile(conn)
    click.echo(trader_profile.as_prompt_context())


@cli.command()
@click.argument("ticker")
@click.argument("side", type=click.Choice(["bid", "ask"]))
@click.argument("count", type=int)
@click.argument("price_cents", type=int)
def execute(ticker, side, count, price_cents):
    """Place a real order after explicit confirmation. Nothing else in klash
    can call this — see `klash agency show`."""
    config = load_config(ENV_PATH)
    conn = db.connect(config.db_path)
    level = int(db.get_setting(conn, "agency_level", "0"))
    agency.validate_level(level)  # currently always SUGGEST_ONLY; execute is manual either way

    price_dollars = f"{price_cents / 100:.4f}"
    count_str = f"{count:.2f}"

    click.echo("About to place this order on Kalshi:")
    click.echo(f"  Ticker: {ticker}")
    click.echo(f"  Side: {side}")
    click.echo(f"  Count: {count}")
    click.echo(f"  Price: {price_cents}c (${price_dollars})")
    click.echo(f"  Environment: {config.kalshi_env}")
    if click.prompt("Type 'yes' to confirm", default="") != "yes":
        click.echo("Cancelled.")
        return

    kalshi = KalshiClient(config)
    result = kalshi.create_order(ticker=ticker, side=side, count=count_str, price=price_dollars)

    linked = conn.execute(
        "SELECT id FROM suggestions WHERE market_ticker = ? ORDER BY id DESC LIMIT 1",
        (ticker,),
    ).fetchone()

    conn.execute(
        "INSERT INTO decisions "
        "(suggestion_id, market_ticker, decided_at, action, outcome_side, size, price_cents, source, notes) "
        "VALUES (?, ?, ?, 'take', NULL, ?, ?, 'manual', ?)",
        (
            linked["id"] if linked else None,
            ticker,
            _now(),
            count,
            price_cents,
            json.dumps(result, default=str),
        ),
    )
    conn.commit()
    click.echo(f"Order placed: {result}")


@click.group(name="agency")
def agency_group():
    """Show or set klash's agency level. Only level 0 (suggest-only) is
    implemented — raising it further isn't yet possible."""


cli.add_command(agency_group)


@agency_group.command(name="show")
def agency_show():
    config = load_config(ENV_PATH)
    conn = db.connect(config.db_path)
    level = int(db.get_setting(conn, "agency_level", "0"))
    click.echo(f"Agency level: {level} ({agency.AgencyLevel(level).name})")
    click.echo("At this level klash only analyzes and suggests. All order placement "
               "requires you to run `klash execute` and type a confirmation.")


@agency_group.command(name="set")
@click.argument("level", type=int)
def agency_set(level):
    try:
        validated = agency.validate_level(level)
    except NotImplementedError as e:
        click.echo(str(e), err=True)
        sys.exit(1)
    config = load_config(ENV_PATH)
    conn = db.connect(config.db_path)
    db.set_setting(conn, "agency_level", str(int(validated)))
    click.echo(f"Agency level set to {int(validated)} ({validated.name}).")
