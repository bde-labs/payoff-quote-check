import json
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

from .model import (
    ACCRUALS, BASES, CARVE_OUTS, CODES, LOAN_TYPES, MAX_BYTES, MAX_LINES, MAX_QUOTES, TREATMENTS,
    Doc, Escrow, InputError, Line, Quote,
)


def parse_json(text: str) -> Any:
    def bad_float(raw: str) -> Any:
        raise ValueError("fractions and exponents are not allowed")

    def bad_const(name: str) -> Any:
        raise ValueError("invalid constant " + name)

    return json.loads(text, parse_float=bad_float, parse_constant=bad_const)


def need(obj: Dict[str, Any], key: str, where: str) -> Any:
    if key not in obj:
        raise InputError(where + ": missing key " + key)
    return obj[key]


def as_obj(v: Any, where: str) -> Dict[str, Any]:
    if not isinstance(v, dict):
        raise InputError(where + " must be an object")
    return v


def as_list(v: Any, where: str) -> List[Any]:
    if not isinstance(v, list):
        raise InputError(where + " must be a list")
    return v


def as_text(v: Any, where: str) -> str:
    if not isinstance(v, str):
        raise InputError(where + " must be a string")
    return v


def as_date(v: Any, where: str) -> date:
    if not isinstance(v, str) or len(v) != 10 or v[4] != "-" or v[7] != "-":
        raise InputError(where + " is not an ISO date")
    try:
        out = date(int(v[0:4]), int(v[5:7]), int(v[8:10]))
    except ValueError:
        raise InputError(where + " is not an ISO date")
    if not 1900 <= out.year <= 2100:
        raise InputError(where + " must be in the years 1900 to 2100")
    return out


def opt_date(obj: Dict[str, Any], key: str, where: str) -> Optional[date]:
    v = obj.get(key)
    return None if v is None else as_date(v, where + "." + key)


def as_dec(v: Any, where: str) -> Decimal:
    if isinstance(v, bool) or not isinstance(v, (int, str)):
        raise InputError(where + " must be a number or a decimal string")
    if isinstance(v, str) and (not v or v.strip() != v or "e" in v.lower() or "n" in v.lower()):
        raise InputError(where + " is not a decimal")
    try:
        out = Decimal(v)
    except InvalidOperation:
        raise InputError(where + " is not a decimal")
    if not out.is_finite():
        raise InputError(where + " is not a decimal")
    if abs(out) > 10 ** 12:
        raise InputError(where + " is out of range")
    return out


def enum(v: Any, allowed: tuple, where: str) -> str:
    if not isinstance(v, str) or v not in allowed:
        raise InputError(where + " must be one of " + ", ".join(allowed))
    return v


def load_line(raw: Any, where: str) -> Line:
    o = as_obj(raw, where)
    occ = o.get("occurrences")
    if occ is not None and (isinstance(occ, bool) or not isinstance(occ, int) or occ < 0):
        raise InputError(where + ".occurrences must be a whole number")
    cap = o.get("cap_each")
    desc = o.get("description", "")
    basis = o.get("basis", "")
    return Line(
        enum(need(o, "code", where), CODES, where + ".code"),
        as_dec(need(o, "amount", where), where + ".amount"),
        as_text(basis if basis is not None else "", where + ".basis"),
        as_text(desc if desc is not None else "", where + ".description"),
        opt_date(o, "date", where),
        occ,
        None if cap is None else as_dec(cap, where + ".cap_each"),
    )


def load_quote(raw: Any, where: str) -> Quote:
    o = as_obj(raw, where)
    qid = as_text(need(o, "id", where), where + ".id")
    if not qid or len(qid) > 40:
        raise InputError(where + ".id must be 1 to 40 characters")
    where = "quote " + qid
    loan = enum(need(o, "loan_type", where), LOAN_TYPES, where + ".loan_type")
    closing = opt_date(o, "fha_closing_date", where)
    if loan == "fha" and closing is None:
        raise InputError(where + ": missing key fha_closing_date")
    notice = o.get("fha_pre2015_notice_given", False)
    if not isinstance(notice, bool):
        raise InputError(where + ".fha_pre2015_notice_given must be true or false")
    upb = as_dec(need(o, "upb", where), where + ".upb")
    if upb < 0:
        raise InputError(where + ".upb must not be negative")
    lpi = as_date(need(o, "lpi_date", where), where + ".lpi_date")
    funds = as_date(need(o, "funds_date", where), where + ".funds_date")
    if funds < lpi:
        raise InputError(where + ": funds_date is before lpi_date")
    req = as_obj(need(o, "request", where), where + ".request")
    carve = req.get("carve_out")
    if carve is not None:
        enum(carve, CARVE_OUTS, where + ".request.carve_out")
    esc = as_obj(need(o, "escrow", where), where + ".escrow")
    err = o.get("error_notice")
    err_received = err_response = None
    if err is not None:
        eo = as_obj(err, where + ".error_notice")
        err_received = as_date(need(eo, "received_date", where + ".error_notice"), where + ".error_notice.received_date")
        err_response = opt_date(eo, "response_date", where + ".error_notice")
    raw_lines = as_list(need(o, "lines", where), where + ".lines")
    if len(raw_lines) > MAX_LINES:
        raise InputError(where + ".lines holds at most 40 lines")
    susp = as_dec(o.get("suspense_balance", 0), where + ".suspense_balance")
    return Quote(
        qid, loan, closing, notice, upb,
        as_dec(need(o, "rate", where), where + ".rate"),
        enum(need(o, "basis", where), BASES, where + ".basis"),
        lpi, funds,
        enum(need(o, "accrual_end", where), ACCRUALS, where + ".accrual_end"),
        as_date(need(req, "received_date", where + ".request"), where + ".request.received_date"),
        opt_date(req, "sent_date", where + ".request"),
        carve, susp,
        Escrow(
            as_dec(need(esc, "balance", where + ".escrow"), where + ".escrow.balance"),
            enum(need(esc, "treatment", where + ".escrow"), TREATMENTS, where + ".escrow.treatment"),
            opt_date(esc, "payoff_paid_date", where + ".escrow"),
            opt_date(esc, "refund_sent_date", where + ".escrow"),
        ),
        err_received, err_response,
        [load_line(x, where + ".lines[" + str(i) + "]") for i, x in enumerate(raw_lines)],
        as_dec(need(o, "stated_total", where), where + ".stated_total"),
    )


def load_text(path: str, text: str) -> Doc:
    try:
        data = parse_json(text)
    except ValueError:
        raise InputError("invalid JSON")
    root = as_obj(data, "top level")
    cal = as_obj(need(root, "servicer_calendar", "top level"), "servicer_calendar")
    days = as_list(need(cal, "open_weekdays", "servicer_calendar"), "servicer_calendar.open_weekdays")
    if not days or any(isinstance(d, bool) or not isinstance(d, int) or not 0 <= d <= 6 for d in days):
        raise InputError("servicer_calendar.open_weekdays must be a list of whole numbers 0 to 6")
    closed = [as_date(x, "servicer_calendar.closed_dates") for x in as_list(cal.get("closed_dates", []), "servicer_calendar.closed_dates")]
    hols = [as_date(x, "reg_x_holidays") for x in as_list(need(root, "reg_x_holidays", "top level"), "reg_x_holidays")]
    quotes = as_list(need(root, "quotes", "top level"), "quotes")
    if not 1 <= len(quotes) <= MAX_QUOTES:
        raise InputError("quotes must hold 1 to 100 quotes")
    return Doc(path, set(days), set(closed), set(hols), [load_quote(q, "quotes[" + str(i) + "]") for i, q in enumerate(quotes)])


def load_file(path: str) -> Doc:
    try:
        with open(path, "rb") as fh:
            raw = fh.read(MAX_BYTES + 1)
    except OSError:
        raise InputError("cannot read the file")
    if len(raw) > MAX_BYTES:
        raise InputError("file is larger than 200000 bytes")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("invalid JSON")
    return load_text(path, text)
