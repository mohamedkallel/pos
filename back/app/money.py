"""Scale for prices stored as integers.

Amounts stay in the currency's minor unit. Euros use cents (100).
Tunisian dinars use millimes (1000). Zero-decimal currencies use 1.
"""

from decimal import Decimal

_FACTOR_BY_CODE = {
    "TND": 1000,
    "BHD": 1000,
    "KWD": 1000,
    "OMR": 1000,
    "JPY": 1,
    "KRW": 1,
}


def minor_unit_factor(currency_code: str | None) -> int:
    code = (currency_code or "").strip().upper()
    return _FACTOR_BY_CODE.get(code, 100)


def minor_fraction_digits(currency_code: str | None) -> int:
    factor = minor_unit_factor(currency_code)
    if factor >= 1000:
        return 3
    if factor <= 1:
        return 0
    return 2


def format_minor_amount(amount_minor: int | None, currency_code: str | None = None) -> str:
    factor = minor_unit_factor(currency_code)
    digits = minor_fraction_digits(currency_code)
    value = Decimal(amount_minor or 0) / factor
    return f"{value:.{digits}f}"
