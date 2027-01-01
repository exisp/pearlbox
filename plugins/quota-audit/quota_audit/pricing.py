"""Turn a mix of tokens into one number, using public list prices as the weights."""

import json
import re
from pathlib import Path
from typing import Optional

from .ledger import Usage

TABLE = json.loads((Path(__file__).parent / "prices.json").read_text(encoding="utf-8"))
KINDS = ("input", "write_5m", "write_1h", "cache_read", "output")


def base_model(name: str) -> str:
    """`claude-haiku-4-5-20251001` and `claude-opus-5-6[1m]` are priced under their short names."""
    return re.sub(r"(-\d{8})?(\[\w+\])?$", "", name)


def costs(usage: Usage) -> Optional[dict]:
    """List price in dollars of each kind of token in one response, or None when the model has no known price."""
    price = TABLE["models"].get(base_model(usage.model))
    if price is None:
        return None
    times = 1e-6
    long_prompt = price.get("long_prompt")
    if long_prompt and usage.input + usage.write_5m + usage.write_1h + usage.cache_read > long_prompt["over"]:
        times *= long_prompt["times"]
    return {kind: getattr(usage, kind) * price.get(kind, 0) * times for kind in KINDS}


def cost(usage: Usage) -> Optional[float]:
    """List price of one response in dollars, or None when the model has no known price."""
    dollars = costs(usage)
    return None if dollars is None else sum(dollars.values())
