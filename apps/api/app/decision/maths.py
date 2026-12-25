"""Loan arithmetic (SDD 10.4 to 10.6). Whole paise in and out, Decimal in between."""

from decimal import ROUND_HALF_UP, Decimal

from app.core.schemas import Instalment
from app.decision.policy import Policy


def half_up(amount: Decimal) -> int:
    return int(amount.quantize(Decimal(1), ROUND_HALF_UP))


def round_down(amount: Decimal | int, step: int) -> int:
    return int(amount // step) * step


def percent_of(amount: int, percent: int) -> int:
    return half_up(Decimal(amount) * percent / 100)


def _monthly(annual_rate_bps: int) -> Decimal:
    return Decimal(annual_rate_bps) / 10000 / 12


def _present_value_of_one(annual_rate_bps: int, months: int) -> Decimal:
    """What one paisa a month for `months` months is worth today."""
    i = _monthly(annual_rate_bps)
    growth = (1 + i) ** months
    return (growth - 1) / (i * growth)


def capacity(income: int, obligations: int, annual_rate_bps: int, months: int, p: Policy) -> int:
    max_emi = Decimal(income) * p.max_obligations_percent / 100 - obligations
    if max_emi <= 0:
        return 0
    return round_down(
        max_emi * _present_value_of_one(annual_rate_bps, months), p.rounding_step_paise
    )


def emi(principal: int, annual_rate_bps: int, months: int) -> int:
    return half_up(principal / _present_value_of_one(annual_rate_bps, months))


def schedule(principal: int, annual_rate_bps: int, months: int) -> list[Instalment]:
    """Equal instalments, except the last one, which clears the exact balance."""
    i, regular = _monthly(annual_rate_bps), emi(principal, annual_rate_bps, months)
    rows, balance = [], principal
    for number in range(1, months + 1):
        interest = half_up(balance * i)
        repaid = balance if number == months else regular - interest
        rows.append(
            Instalment(
                number=number,
                opening_paise=balance,
                instalment_paise=repaid + interest,
                principal_paise=repaid,
                interest_paise=interest,
                closing_paise=balance - repaid,
            )
        )
        balance -= repaid
    return rows


def apr_bps(net_disbursed: int, instalments: list[int]) -> int:
    """12 times the monthly rate at which the instalments are worth the net amount today."""
    low, high = Decimal(0), Decimal(1)
    for _ in range(64):
        rate = (low + high) / 2
        value = Decimal(0)
        for instalment in reversed(instalments):
            value = (value + instalment) / (1 + rate)
        low, high = (rate, high) if value > net_disbursed else (low, rate)
    return half_up(low * 12 * 10000)


def exit_amount(principal: int, apr: int, days_used: int) -> int:
    """OFR-08: principal plus the APR for the days used, on a 365-day basis."""
    return principal + half_up(Decimal(principal) * apr * days_used / 10000 / 365)
