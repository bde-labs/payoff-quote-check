import calendar
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Callable, Set

CENT = Decimal("0.01")


def cents(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def nth_day_after(start: date, n: int, is_open: Callable[[date], bool]) -> date:
    day = start
    count = 0
    while count < n:
        day = day + timedelta(days=1)
        if is_open(day):
            count += 1
    return day


def servicer_open(weekdays: Set[int], closed: Set[date]) -> Callable[[date], bool]:
    return lambda d: d.weekday() in weekdays and d not in closed


def weekday_open(holidays: Set[date]) -> Callable[[date], bool]:
    return lambda d: d.weekday() < 5 and d not in holidays


def add_months(d: date, months: int) -> date:
    total = d.year * 12 + (d.month - 1) + months
    year, month = total // 12, total % 12 + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def next_first(d: date) -> date:
    return d if d.day == 1 else add_months(d.replace(day=1), 1)


def day_count(lpi: date, end: date, inclusive: bool) -> int:
    return (end - lpi).days + (1 if inclusive else 0)


def interest(upb: Decimal, rate: Decimal, basis: str, lpi: date, end: date, inclusive: bool) -> Decimal:
    annual = upb * rate / Decimal(100)
    stop = end + timedelta(days=1) if inclusive else end
    if basis == "fannie":
        months = 0
        while add_months(lpi, months + 1) <= stop:
            months += 1
        rest = (stop - add_months(lpi, months)).days
        return cents(annual / Decimal(12)) * months + cents(annual * rest / Decimal(365))
    return cents(annual * day_count(lpi, end, inclusive) / Decimal(basis))


def per_diem_first(upb: Decimal, rate: Decimal, basis: str, lpi: date, end: date, inclusive: bool) -> Decimal:
    if basis == "fannie":
        return interest(upb, rate, basis, lpi, end, inclusive)
    per_day = cents(upb * rate / Decimal(100) / Decimal(basis))
    return per_day * day_count(lpi, end, inclusive)


def close_to(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= CENT


def money(x: Decimal) -> str:
    return str(cents(x))
