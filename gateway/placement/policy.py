"""Data-residency placement policies (India's DPDP Act motivates the `recoverable_in_india` rule).

Each policy sets the minimum number of a segment's k+m shards that must sit on providers whose
jurisdiction is "IN":
- any                   no constraint
- recoverable_in_india  >= k  -> the segment can always be rebuilt from Indian providers alone,
                                and providers abroad (<= m shards) can never rebuild it
- india_only            k + m -> nothing leaves India
"""

from __future__ import annotations

import enum

INDIA = "IN"


class Policy(enum.Enum):
    ANY = "any"
    RECOVERABLE_IN_INDIA = "recoverable_in_india"
    INDIA_ONLY = "india_only"


# Older names, still accepted from clients and found in old rows.
ALIASES = {"standard": Policy.ANY, "sensitive": Policy.RECOVERABLE_IN_INDIA}


class PolicyError(ValueError):
    """The policy is unknown, or cannot be satisfied by the configured providers."""


def parse(name: str) -> Policy:
    key = name.strip().lower()
    if key in ALIASES:
        return ALIASES[key]
    try:
        return Policy(key)
    except ValueError:
        options = sorted([p.value for p in Policy] + list(ALIASES))
        raise PolicyError(f"unknown policy {name!r}; use one of {options}") from None


def min_in_shards(policy: Policy, k: int, m: int) -> int:
    return {Policy.ANY: 0, Policy.RECOVERABLE_IN_INDIA: k, Policy.INDIA_ONLY: k + m}[policy]


def check_feasible(policy: Policy, in_providers: int, cap: int, k: int, m: int) -> None:
    """Raise PolicyError if not enough Indian providers exist to place the required shards."""
    need = min_in_shards(policy, k, m)
    if in_providers * cap < need:
        need_providers = -(-need // cap)
        raise PolicyError(
            f"policy {policy.value} needs {need} shards per segment in India, i.e. at least "
            f"{need_providers} providers with jurisdiction IN; {in_providers} configured"
        )
