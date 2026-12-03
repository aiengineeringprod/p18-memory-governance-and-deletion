"""Retention rule: a record of a kind expires once it is older than the kind's maximum age.

Policies are versioned per tenant and kind. The version in force is written to the audit event
of every sweep, so an auditor can see which rule deleted what. Without a stored policy, the
platform default applies with version 0.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

DEFAULT_MAX_AGE_DAYS = 365


@dataclass(frozen=True)
class RetentionRule:
    kind: str
    max_age_days: int
    version: int

    @property
    def label(self) -> str:
        return f"retention:{self.kind}:v{self.version}"


def default_rule(kind: str) -> RetentionRule:
    return RetentionRule(kind=kind, max_age_days=DEFAULT_MAX_AGE_DAYS, version=0)


def cutoff_for(now: datetime, rule: RetentionRule) -> datetime:
    return now - timedelta(days=rule.max_age_days)


def is_expired(created_at: datetime, rule: RetentionRule, now: datetime) -> bool:
    return created_at <= cutoff_for(now, rule)
