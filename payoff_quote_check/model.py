from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import List, Optional, Set

MAX_BYTES = 200000
MAX_QUOTES = 100
MAX_LINES = 40
LOAN_TYPES = ("conventional", "va", "fha")
BASES = ("365", "360", "366", "fannie")
ACCRUALS = ("exclusive", "inclusive")
CARVE_OUTS = ("bankruptcy", "foreclosure", "reverse", "shared_appreciation", "disaster")
TREATMENTS = ("netted", "refund", "new_escrow")
CODES = (
    "principal", "interest", "late_fee", "corporate_advance", "recording_fee", "payoff_statement_fee",
    "other_fee", "suspense_credit", "escrow_credit", "escrow_shortage", "refund_credit",
)
FEE_CODES = ("late_fee", "corporate_advance", "recording_fee", "payoff_statement_fee", "other_fee")
FHA_CUTOFF = date(2015, 1, 21)


class InputError(Exception):
    """Invalid input; the CLI exits 2."""


@dataclass
class Finding:
    quote: str
    check: str
    severity: str
    message: str


@dataclass
class Line:
    code: str
    amount: Decimal
    basis: str
    description: str
    when: Optional[date]
    occurrences: Optional[int]
    cap_each: Optional[Decimal]


@dataclass
class Escrow:
    balance: Decimal
    treatment: str
    payoff_paid: Optional[date]
    refund_sent: Optional[date]


@dataclass
class Quote:
    id: str
    loan_type: str
    fha_closing: Optional[date]
    notice_given: bool
    upb: Decimal
    rate: Decimal
    basis: str
    lpi: date
    funds: date
    accrual: str
    received: date
    sent: Optional[date]
    carve_out: Optional[str]
    suspense: Decimal
    escrow: Escrow
    err_received: Optional[date]
    err_response: Optional[date]
    lines: List[Line]
    stated_total: Decimal


@dataclass
class Doc:
    path: str
    open_weekdays: Set[int]
    closed: Set[date]
    holidays: Set[date]
    quotes: List[Quote]
