"""Derives a summary of the user's actual trading behavior from synced
Kalshi fills, so the analyst agent can adapt its suggestions to how this
specific person bets rather than giving generic advice.

Everything here is plain aggregation over real history (`klash sync`
populates `fills`) — no model training, just prompt-time context.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field


def _category(ticker: str) -> str:
    """Kalshi tickers are '<SERIES>-<EVENT>-<OUTCOME>'; the series prefix is
    a reasonable proxy for market category without extra API calls."""
    return ticker.split("-")[0] if ticker else "UNKNOWN"


@dataclass
class TradingProfile:
    total_fills: int = 0
    avg_price_cents: float | None = None
    avg_count: float | None = None
    yes_fraction: float | None = None  # share of fills that were 'yes' contracts
    longshot_fraction: float | None = None  # fills bought at <20c or >80c
    midrange_fraction: float | None = None  # fills bought at 40-60c
    by_category: dict[str, dict] = field(default_factory=dict)

    def as_prompt_context(self) -> str:
        if self.total_fills == 0:
            return (
                "No trading history synced yet — this user has no observed "
                "betting pattern. Give balanced, well-reasoned suggestions "
                "without assuming a particular risk appetite."
            )

        top_categories = sorted(
            self.by_category.items(), key=lambda kv: kv[1]["count"], reverse=True
        )[:5]
        categories_str = ", ".join(
            f"{cat} ({stats['count']} trades, avg {stats['avg_price_cents']:.0f}c)"
            for cat, stats in top_categories
        )

        return (
            f"User's observed trading profile ({self.total_fills} historical fills):\n"
            f"- Average entry price: {self.avg_price_cents:.0f} cents\n"
            f"- Average position size: {self.avg_count:.1f} contracts\n"
            f"- Buys YES {self.yes_fraction * 100:.0f}% of the time, NO {100 - self.yes_fraction * 100:.0f}%\n"
            f"- {self.longshot_fraction * 100:.0f}% of trades are longshots (<20c or >80c entry)\n"
            f"- {self.midrange_fraction * 100:.0f}% of trades are near coin-flip odds (40-60c entry)\n"
            f"- Most active categories: {categories_str or 'none'}\n"
            "Use this to calibrate suggestions to this user's actual risk "
            "appetite and focus areas — don't suggest bet sizes or odds "
            "wildly outside their observed pattern without flagging why."
        )


def compute_profile(conn: sqlite3.Connection) -> TradingProfile:
    rows = conn.execute(
        "SELECT market_ticker, outcome_side, count, price_cents FROM fills"
    ).fetchall()

    if not rows:
        return TradingProfile()

    total_fills = len(rows)
    total_price = sum(r["price_cents"] for r in rows)
    total_count = sum(r["count"] for r in rows)
    yes_count = sum(1 for r in rows if r["outcome_side"] == "yes")
    longshot_count = sum(
        1 for r in rows if r["price_cents"] < 20 or r["price_cents"] > 80
    )
    midrange_count = sum(1 for r in rows if 40 <= r["price_cents"] <= 60)

    by_category: dict[str, dict] = {}
    for r in rows:
        cat = _category(r["market_ticker"])
        bucket = by_category.setdefault(cat, {"count": 0, "_price_sum": 0})
        bucket["count"] += 1
        bucket["_price_sum"] += r["price_cents"]
    for stats in by_category.values():
        stats["avg_price_cents"] = stats["_price_sum"] / stats["count"]
        del stats["_price_sum"]

    return TradingProfile(
        total_fills=total_fills,
        avg_price_cents=total_price / total_fills,
        avg_count=total_count / total_fills,
        yes_fraction=yes_count / total_fills,
        longshot_fraction=longshot_count / total_fills,
        midrange_fraction=midrange_count / total_fills,
        by_category=by_category,
    )
