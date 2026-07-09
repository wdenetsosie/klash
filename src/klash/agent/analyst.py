"""Produces a structured market thesis via the Claude API. This module only
ever *reads* market data and *writes* a suggestion to the caller — it has no
access to the Kalshi client and cannot place orders. See agency.py."""

import json

import anthropic

from klash.agent.prompts import SYSTEM_PROMPT, build_user_prompt
from klash.profile import TradingProfile

MODEL = "claude-opus-4-8"

SUGGESTION_SCHEMA = {
    "type": "object",
    "properties": {
        "view": {
            "type": "string",
            "description": "One or two sentence summary of the analyst's view on this market.",
        },
        "confidence": {
            "type": "integer",
            "description": "Confidence in this view, 0-100.",
        },
        "suggested_side": {
            "type": "string",
            "enum": ["yes", "no", "no_opinion"],
        },
        "suggested_max_contracts": {
            "type": "integer",
            "description": "A conservative upper bound on position size given the user's "
            "observed sizing habits, or 0 if suggested_side is no_opinion.",
        },
        "reasoning": {
            "type": "string",
            "description": "The full reasoning behind the view, including what could change it.",
        },
        "risk_notes": {
            "type": "string",
            "description": "Specific risks or uncertainties about this market.",
        },
    },
    "required": [
        "view",
        "confidence",
        "suggested_side",
        "suggested_max_contracts",
        "reasoning",
        "risk_notes",
    ],
    "additionalProperties": False,
}


def analyze_market(
    client: anthropic.Anthropic, market_snapshot: str, profile: TradingProfile
) -> tuple[dict, str]:
    """Returns (parsed_suggestion, raw_response_text). Makes no changes to any
    external system — pure analysis."""
    response = client.messages.create(
        model=MODEL,
        max_tokens=2048,
        system=SYSTEM_PROMPT,
        thinking={"type": "adaptive"},
        output_config={
            "effort": "medium",
            "format": {"type": "json_schema", "schema": SUGGESTION_SCHEMA},
        },
        messages=[
            {
                "role": "user",
                "content": build_user_prompt(market_snapshot, profile.as_prompt_context()),
            }
        ],
    )

    raw_text = next(b.text for b in response.content if b.type == "text")
    return json.loads(raw_text), raw_text
