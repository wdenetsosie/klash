# klash

An agentic Kalshi research assistant. **It only ever analyzes and suggests —
it never places an order on its own.** Every trade decision is yours; klash's
job is to (1) give you a well-reasoned thesis on markets you point it at, and
(2) learn your actual betting patterns from your synced Kalshi history so its
suggestions get more calibrated to how you trade.

Targets Kalshi's **demo (paper trading)** environment by default. See
[Agency levels](#agency-levels) for how automation is gated.

## Setup

### 1. Get a Kalshi demo API key

Sign up for a Kalshi **demo** account (separate from any live account) and
generate an API key from its profile settings. You'll get a Key ID and a
private key in `RSA_PRIVATE_KEY` format — save the private key to a `.pem`
file. **Do not use your live-account key here** unless you've deliberately
decided to point klash at real money (`KALSHI_ENV=prod`).

### 2. Get an Anthropic API key

From [console.anthropic.com](https://console.anthropic.com). This powers the
market analysis.

### 3. Install

```bash
python3 -m venv .venv
.venv/bin/pip install -e . -r requirements.txt
```

### 4. Initialize

```bash
.venv/bin/klash init
```

Prompts for your Kalshi environment/key/private-key-path and your Anthropic
key, writes them to a gitignored `.env`, and creates the local SQLite DB
(`klash.db` by default).

## Usage

```bash
klash sync            # pull balance/positions/fills from Kalshi — this is how
                       # klash learns your betting history, no manual logging
klash profile         # show what klash has learned about how you trade
klash scan --limit 10 # analyze open markets, print + store suggestions
klash suggestions     # list past suggestions
klash execute TICKER SIDE COUNT PRICE_CENTS
                       # place a real order — always prints the order and
                       # requires you to type "yes" to confirm
klash agency show      # show the current agency level
```

## Agency levels

Everything klash does automatically is read-only: pulling markets, pulling
your history, and generating suggestions. The only code path that can place
an order is the interactive `klash execute` command, which always prints the
full order and requires a typed confirmation — nothing else in the codebase
calls the Kalshi order-creation endpoint. This is enforced by a single choke
point, `src/klash/agency.py`.

Only agency level `0` (suggest-only) is implemented. `klash agency set N` for
any `N > 0` raises an error rather than silently no-opping — there's no
autonomous execution to opt into yet. Raising the level in the future means
writing and wiring a new code path through `agency.py`, not flipping a flag.

## How the learning works

`klash sync` pulls your fills (what you actually bought, at what price, in
what markets) from Kalshi into a local `fills` table — this is the ground
truth for "how do I actually bet," not a manually-maintained log. `klash
profile` (`src/klash/profile.py`) aggregates that history into a summary —
entry price distribution, position sizing, YES/NO lean, category focus — and
that summary is injected into every `klash scan` prompt so Claude's
suggestions are calibrated to your actual risk appetite instead of generic
advice.

## Project layout

```
src/klash/
  cli.py             CLI commands (click)
  config.py          .env loading
  db.py               SQLite schema
  kalshi_client.py    RSA-PSS signed Kalshi REST client
  agency.py           the "only I decide" choke point
  profile.py          learns your trading profile from synced fills
  agent/
    analyst.py         Claude-powered market analysis -> structured suggestion
    prompts.py          prompt templates
tests/                 unit tests (signing + profile stats; no live API calls)
```

## Out of scope for v1

- No auto-execution at any agency level
- No web UI — CLI only
- No production/live-money wiring by default (opt in explicitly via `KALSHI_ENV=prod`)
- No model fine-tuning — the trading profile is stat-based, computed fresh each run
