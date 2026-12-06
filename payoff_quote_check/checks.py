from datetime import date
from decimal import Decimal
from typing import List, Optional

from .calc import (
    cents, close_to, interest, money, next_first, nth_day_after, per_diem_first, servicer_open, weekday_open,
)
from .model import BASES, FEE_CODES, FHA_CUTOFF, Doc, Finding, Quote


def check_send_by(doc: Doc, q: Quote) -> List[Finding]:
    out: List[Finding] = []
    deadline = nth_day_after(q.received, 7, servicer_open(doc.open_weekdays, doc.closed))
    if q.carve_out is not None:
        out.append(Finding(q.id, "send-by", "info", "carve-out " + q.carve_out + ": reasonable time; seven-day limit does not apply"))
    elif q.sent is None:
        out.append(Finding(q.id, "send-by", "error", "no sent date; payoff statement was due " + str(deadline)))
    elif q.sent > deadline:
        out.append(Finding(q.id, "send-by", "error", "sent " + str(q.sent) + " is after the deadline " + str(deadline)))
    if q.err_received is not None:
        due = nth_day_after(q.err_received, 7, weekday_open(doc.holidays))
        if q.err_response is None:
            out.append(Finding(q.id, "send-by", "error", "no response to the error notice; due " + str(due)))
        elif q.err_response > due:
            out.append(Finding(q.id, "send-by", "error", "error notice answered " + str(q.err_response) + " after the deadline " + str(due)))
    return out


def stated_interest(q: Quote) -> Optional[Decimal]:
    found = [x.amount for x in q.lines if x.code == "interest"]
    return found[0] if len(found) == 1 else None


def check_interest(q: Quote) -> List[Finding]:
    out: List[Finding] = []
    stated = stated_interest(q)
    if stated is None:
        return [Finding(q.id, "interest", "error", "expected exactly one interest line")]
    inc = q.accrual == "inclusive"
    exact = interest(q.upb, q.rate, q.basis, q.lpi, q.funds, inc)
    rounded = per_diem_first(q.upb, q.rate, q.basis, q.lpi, q.funds, inc)
    first = next_first(q.funds)
    to_first = interest(q.upb, q.rate, q.basis, q.lpi, first, inc)
    jump = first != q.funds
    if q.loan_type == "fha" and q.fha_closing is not None and jump:
        if q.fha_closing >= FHA_CUTOFF:
            if close_to(stated, to_first) and not close_to(stated, exact):
                return [Finding(q.id, "interest", "error", "FHA loan closed on or after 2015-01-21: interest must stop on the funds date (24 CFR 203.558(a)); stated " + money(stated) + " runs to " + str(first) + ", expected " + money(exact))]
        elif q.notice_given:
            if close_to(stated, to_first):
                return out
        elif close_to(stated, to_first) and not close_to(stated, exact):
            return [Finding(q.id, "interest", "error", "FHA loan closed before 2015-01-21: interest to the next 1st needs the HUD notice (24 CFR 203.558(b)(2)-(3)); stated " + money(stated) + " runs to " + str(first) + ", expected " + money(exact))]
    if rounded != exact and stated == rounded:
        out.append(Finding(q.id, "interest", "info", "stated interest " + money(stated) + " is the per diem rounded first (" + money(exact) + " rounded once)"))
    elif not close_to(stated, exact):
        msg = "stated interest " + money(stated) + " differs from expected " + money(exact) + " (basis " + q.basis + ")"
        for b in BASES:
            if b != q.basis and close_to(stated, interest(q.upb, q.rate, b, q.lpi, q.funds, inc)):
                msg += "; it matches basis " + b
                break
        out.append(Finding(q.id, "interest", "error", msg))
    return out


def check_conservation(doc: Doc, q: Quote) -> List[Finding]:
    out: List[Finding] = []
    total = sum((x.amount for x in q.lines), Decimal(0))
    if cents(total) != cents(q.stated_total):
        out.append(Finding(q.id, "conservation", "error", "stated total " + money(q.stated_total) + " differs from the sum of the lines " + money(total)))
    principal = [x.amount for x in q.lines if x.code == "principal"]
    if len(principal) != 1 or principal[0] != q.upb:
        out.append(Finding(q.id, "conservation", "error", "expected exactly one principal line equal to the unpaid balance " + money(q.upb)))
    if q.suspense > 0:
        credits = [x.amount for x in q.lines if x.code == "suspense_credit"]
        if len(credits) != 1 or credits[0] != -q.suspense:
            out.append(Finding(q.id, "conservation", "error", "suspense balance " + money(q.suspense) + " needs exactly one suspense_credit of " + money(-q.suspense)))
    e = q.escrow
    esc = [x for x in q.lines if x.code in ("escrow_credit", "escrow_shortage")]
    if e.balance == 0:
        pass
    elif e.treatment == "netted":
        want = "escrow_credit" if e.balance >= 0 else "escrow_shortage"
        if len(esc) != 1 or esc[0].code != want or esc[0].amount != -e.balance:
            out.append(Finding(q.id, "conservation", "error", "escrow netted: expected exactly one " + want + " of " + money(-e.balance)))
        if e.refund_sent is not None:
            out.append(Finding(q.id, "conservation", "error", "escrow credited twice: netted against the payoff and refunded on " + str(e.refund_sent)))
    else:
        if esc:
            out.append(Finding(q.id, "conservation", "error", "escrow " + e.treatment + ": no escrow line is allowed in the payoff"))
        if e.treatment == "refund":
            if e.payoff_paid is None or e.refund_sent is None:
                out.append(Finding(q.id, "conservation", "error", "escrow refund needs payoff_paid_date and refund_sent_date"))
            else:
                due = nth_day_after(e.payoff_paid, 20, weekday_open(doc.holidays))
                if e.refund_sent > due:
                    out.append(Finding(q.id, "conservation", "error", "escrow refund sent " + str(e.refund_sent) + " is after the deadline " + str(due)))
    return out


def check_fees(q: Quote) -> List[Finding]:
    out: List[Finding] = []
    for i, x in enumerate(q.lines):
        if x.code not in FEE_CODES:
            continue
        where = "lines[" + str(i) + "] " + x.code
        if not x.basis.strip():
            out.append(Finding(q.id, "fees", "error", where + " has no basis"))
        if x.code == "late_fee":
            occ = x.occurrences or 0
            if occ < 1:
                out.append(Finding(q.id, "fees", "error", where + " needs occurrences of at least 1"))
            elif x.cap_each is None or x.amount > x.cap_each * occ:
                cap = "no cap_each" if x.cap_each is None else "cap " + money(x.cap_each * occ)
                out.append(Finding(q.id, "fees", "error", where + " " + money(x.amount) + " exceeds the note: " + cap))
        elif x.code == "corporate_advance" and (not x.description.strip() or x.when is None):
            out.append(Finding(q.id, "fees", "error", where + " needs a description and a date"))
        elif x.code == "other_fee" and x.description.strip().lower() in ("", "service fee"):
            out.append(Finding(q.id, "fees", "warning", where + " has a vague label; itemize it"))
        elif x.code == "payoff_statement_fee":
            out.append(Finding(q.id, "fees", "warning", where + ": authorization disputed; see CFPB Salom amicus"))
    return out


def audit_quote(doc: Doc, q: Quote) -> List[Finding]:
    return check_send_by(doc, q) + check_interest(q) + check_conservation(doc, q) + check_fees(q)


def summary(doc: Doc, q: Quote) -> str:
    stated = stated_interest(q)
    deadline = nth_day_after(q.received, 7, servicer_open(doc.open_weekdays, doc.closed))
    return (
        "send_by=" + str(deadline) + " interest=" + (money(stated) if stated is not None else "none")
        + " total=" + money(sum((x.amount for x in q.lines), Decimal(0)))
    )
