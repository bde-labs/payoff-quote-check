import contextlib
import copy
import io
import json
import os
import unittest
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from payoff_quote_check import calc, cli
from payoff_quote_check.checks import audit_quote
from payoff_quote_check.load import load_text
from payoff_quote_check.model import Finding, InputError

HERE = os.path.dirname(os.path.abspath(__file__))
D = Decimal


def sample(name: str) -> str:
    return os.path.join(HERE, "..", "samples", name)


def line(code: str, amount: str, basis: str = "x", **kw: Any) -> Dict[str, Any]:
    d: Dict[str, Any] = {"code": code, "amount": amount, "basis": basis}
    d.update(kw)
    return d


def quote(lines: Optional[List[Dict[str, Any]]] = None, interest: str = "845.89", total: Optional[str] = None, **kw: Any) -> Dict[str, Any]:
    q: Dict[str, Any] = {
        "id": "q1", "loan_type": "conventional", "upb": "250000.00", "rate": "6.500", "basis": "365",
        "lpi_date": "2026-11-01", "funds_date": "2026-11-20", "accrual_end": "exclusive",
        "request": {"received_date": "2026-11-23", "sent_date": "2026-12-03", "carve_out": None},
        "suspense_balance": "0", "escrow": {"balance": "0", "treatment": "refund"},
    }
    q.update(kw)
    ls = [line("principal", q["upb"]), line("interest", interest)] + (lines or [])
    q["lines"] = ls
    q["stated_total"] = total if total is not None else str(sum(D(x["amount"]) for x in ls))
    return q


def full_quote(**kw: Any) -> Dict[str, Any]:
    ls = [
        line("late_fee", "75.00", occurrences=2, cap_each="37.50"),
        line("corporate_advance", "30.00", description="inspection", date="2026-10-15"),
        line("recording_fee", "40.00"),
        line("suspense_credit", "-312.50"),
        line("escrow_credit", "-1840.22"),
    ]
    base = quote(ls, suspense_balance="312.50", escrow={"balance": "1840.22", "treatment": "netted"})
    base.update(kw)
    return base


def doc_text(quotes: List[Dict[str, Any]], open_days: Optional[List[int]] = None, closed: Optional[List[str]] = None,
             hols: Optional[List[str]] = None) -> str:
    return json.dumps({
        "servicer_calendar": {"open_weekdays": open_days or [0, 1, 2, 3, 4], "closed_dates": closed if closed is not None else ["2026-11-26", "2026-12-25"]},
        "reg_x_holidays": hols if hols is not None else ["2026-11-26", "2026-12-25"],
        "quotes": quotes,
    })


def run(q: Dict[str, Any], **kw: Any) -> List[Finding]:
    doc = load_text("mem.json", doc_text([q], **kw))
    return audit_quote(doc, doc.quotes[0])


def texts(found: List[Finding], check: Optional[str] = None, sev: Optional[str] = None) -> List[str]:
    return [f.message for f in found if (check is None or f.check == check) and (sev is None or f.severity == sev)]


def errors(found: List[Finding], check: str) -> List[str]:
    return texts(found, check, "error")


def cli_run(argv: List[str]) -> Tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


def bad_input(text: str) -> str:
    try:
        load_text("mem.json", text)
    except InputError as exc:
        return str(exc)
    return ""


NL = chr(10)


class SendBy(unittest.TestCase):
    def test_deadline_skips_closed_thursday(self) -> None:
        self.assertEqual(errors(run(quote()), "send-by"), [])
        self.assertIn("send_by=2026-12-03", cli_run([sample("valid.json")])[1])

    def test_sent_on_deadline_passes(self) -> None:
        self.assertEqual(texts(run(quote()), "send-by"), [])

    def test_sent_day_late_errors(self) -> None:
        q = quote(request={"received_date": "2026-11-23", "sent_date": "2026-12-04", "carve_out": None})
        self.assertEqual(errors(run(q), "send-by"), ["sent 2026-12-04 is after the deadline 2026-12-03"])

    def test_saturday_open_moves_deadline(self) -> None:
        found = run(quote(), open_days=[0, 1, 2, 3, 4, 5])
        self.assertEqual(errors(found, "send-by"), ["sent 2026-12-03 is after the deadline 2026-12-02"])

    def test_christmas_closure_deadline(self) -> None:
        ok = quote(request={"received_date": "2026-12-18", "sent_date": "2026-12-30", "carve_out": None})
        late = quote(request={"received_date": "2026-12-18", "sent_date": "2026-12-31", "carve_out": None})
        self.assertEqual(errors(run(ok), "send-by"), [])
        self.assertEqual(errors(run(late), "send-by"), ["sent 2026-12-31 is after the deadline 2026-12-30"])

    def test_carve_out_is_info_only(self) -> None:
        q = quote(request={"received_date": "2026-11-23", "sent_date": "2027-01-15", "carve_out": "foreclosure"})
        found = run(q)
        self.assertEqual(errors(found, "send-by"), [])
        self.assertEqual(texts(found, "send-by", "info"), ["carve-out foreclosure: reasonable time; seven-day limit does not apply"])

    def test_missing_sent_date_errors(self) -> None:
        q = quote(request={"received_date": "2026-11-23", "sent_date": None, "carve_out": None})
        self.assertEqual(errors(run(q), "send-by"), ["no sent date; payoff statement was due 2026-12-03"])

    def test_error_notice_deadline(self) -> None:
        ok = quote(error_notice={"received_date": "2026-11-23", "response_date": "2026-12-03"})
        late = quote(error_notice={"received_date": "2026-11-23", "response_date": "2026-12-04"})
        self.assertEqual(errors(run(ok), "send-by"), [])
        self.assertEqual(errors(run(ok, open_days=[0, 1, 2, 3, 4, 5]), "send-by"), ["sent 2026-12-03 is after the deadline 2026-12-02"])
        self.assertEqual(errors(run(late), "send-by"), ["error notice answered 2026-12-04 after the deadline 2026-12-03"])

    def test_error_notice_without_response_errors(self) -> None:
        q = quote(error_notice={"received_date": "2026-11-23", "response_date": None})
        self.assertEqual(errors(run(q), "send-by"), ["no response to the error notice; due 2026-12-03"])


class Interest(unittest.TestCase):
    def test_basis_365(self) -> None:
        self.assertEqual(texts(run(quote()), "interest"), [])
        self.assertEqual(calc.day_count(date(2026, 11, 1), date(2026, 11, 20), False), 19)

    def test_per_diem_rounded_first_is_info(self) -> None:
        found = run(quote(interest="845.88"))
        self.assertEqual(errors(found, "interest"), [])
        self.assertEqual(len(texts(found, "interest", "info")), 1)

    def test_stated_matching_basis_360_errors_and_names_it(self) -> None:
        found = run(quote(interest="857.64"))
        self.assertEqual(errors(found, "interest"), ["stated interest 857.64 differs from expected 845.89 (basis 365); it matches basis 360"])

    def test_basis_360(self) -> None:
        self.assertEqual(texts(run(quote(interest="857.64", basis="360")), "interest"), [])
        found = run(quote(interest="857.66", basis="360"))
        self.assertEqual(errors(found, "interest"), [])
        self.assertEqual(len(texts(found, "interest", "info")), 1)

    def test_basis_366(self) -> None:
        self.assertEqual(texts(run(quote(interest="843.58", basis="366")), "interest"), [])

    def test_inclusive_adds_a_day(self) -> None:
        self.assertEqual(texts(run(quote(interest="890.41", accrual_end="inclusive")), "interest"), [])
        self.assertEqual(len(errors(run(quote(interest="845.89", accrual_end="inclusive")), "interest")), 1)

    def test_fannie_basis(self) -> None:
        q = quote(interest="1799.38", basis="fannie", funds_date="2026-12-11")
        self.assertEqual(texts(run(q), "interest"), [])
        self.assertEqual(calc.interest(D("250000.00"), D("6.500"), "fannie", date(2026, 11, 1), date(2026, 12, 11), False), D("1799.38"))

    def test_within_a_cent_passes(self) -> None:
        self.assertEqual(texts(run(quote(interest="845.90")), "interest"), [])

    def test_missing_interest_line_errors(self) -> None:
        q = quote()
        q["lines"] = [x for x in q["lines"] if x["code"] != "interest"]
        q["stated_total"] = "250000.00"
        self.assertEqual(errors(run(q), "interest"), ["expected exactly one interest line"])


class Fha(unittest.TestCase):
    def test_pre_2015_with_notice_allows_next_first(self) -> None:
        q = quote(interest="1335.62", loan_type="fha", fha_closing_date="2014-06-01", fha_pre2015_notice_given=True)
        self.assertEqual(texts(run(q), "interest"), [])

    def test_pre_2015_without_notice_errors(self) -> None:
        q = quote(interest="1335.62", loan_type="fha", fha_closing_date="2014-06-01")
        found = errors(run(q), "interest")
        self.assertEqual(len(found), 1)
        self.assertIn("203.558(b)(2)-(3)", found[0])
        self.assertIn("expected 845.89", found[0])

    def test_post_2015_next_first_errors(self) -> None:
        q = quote(interest="1335.62", loan_type="fha", fha_closing_date="2015-01-21")
        found = errors(run(q), "interest")
        self.assertEqual(len(found), 1)
        self.assertIn("203.558(a)", found[0])

    def test_post_2015_funds_date_passes(self) -> None:
        q = quote(interest="845.89", loan_type="fha", fha_closing_date="2015-01-21")
        self.assertEqual(texts(run(q), "interest"), [])

    def test_closing_2015_01_20_follows_pre_rule(self) -> None:
        q = quote(interest="1335.62", loan_type="fha", fha_closing_date="2015-01-20", fha_pre2015_notice_given=True)
        self.assertEqual(texts(run(q), "interest"), [])
        q2 = quote(interest="1335.62", loan_type="fha", fha_closing_date="2015-01-20")
        self.assertIn("203.558(b)(2)-(3)", errors(run(q2), "interest")[0])

    def test_funds_on_first_is_30_days_under_both_rules(self) -> None:
        for closing in ("2014-06-01", "2015-01-21"):
            q = quote(interest="1335.62", funds_date="2026-12-01", loan_type="fha", fha_closing_date=closing)
            self.assertEqual(texts(run(q), "interest"), [])

    def test_conventional_next_first_is_a_plain_mismatch(self) -> None:
        found = errors(run(quote(interest="1335.62")), "interest")
        self.assertEqual(len(found), 1)
        self.assertNotIn("203.558", found[0])


class Conservation(unittest.TestCase):
    def test_netted_quote_passes(self) -> None:
        q = full_quote()
        self.assertEqual(q["stated_total"], "248838.17")
        self.assertEqual(texts(run(q), "conservation"), [])

    def test_refund_quote_passes(self) -> None:
        q = quote([line("late_fee", "75.00", occurrences=2, cap_each="37.50"), line("corporate_advance", "30.00", description="inspection", date="2026-10-15"),
                   line("recording_fee", "40.00"), line("suspense_credit", "-312.50")],
                  suspense_balance="312.50", escrow={"balance": "1840.22", "treatment": "refund", "payoff_paid_date": "2026-11-20", "refund_sent_date": "2026-12-04"})
        self.assertEqual(q["stated_total"], "250678.39")
        self.assertEqual(texts(run(q), "conservation"), [])

    def test_total_one_cent_off_errors(self) -> None:
        q = full_quote(stated_total="248838.18")
        self.assertEqual(errors(run(q), "conservation"), ["stated total 248838.18 differs from the sum of the lines 248838.17"])

    def test_suspense_without_credit_errors(self) -> None:
        q = quote(suspense_balance="312.50")
        self.assertEqual(len(errors(run(q), "conservation")), 1)
        self.assertIn("suspense", errors(run(q), "conservation")[0])

    def test_netted_with_refund_errors(self) -> None:
        q = full_quote(escrow={"balance": "1840.22", "treatment": "netted", "refund_sent_date": "2026-12-01"})
        found = errors(run(q), "conservation")
        self.assertEqual(len(found), 1)
        self.assertIn("escrow credited twice", found[0])

    def test_refund_deadline_is_20_weekdays(self) -> None:
        ok = quote(escrow={"balance": "1840.22", "treatment": "refund", "payoff_paid_date": "2026-11-20", "refund_sent_date": "2026-12-21"})
        late = quote(escrow={"balance": "1840.22", "treatment": "refund", "payoff_paid_date": "2026-11-20", "refund_sent_date": "2026-12-22"})
        self.assertEqual(errors(run(ok, hols=["2026-11-26", "2026-12-25"]), "conservation"), [])
        self.assertEqual(errors(run(late, hols=["2026-11-26", "2026-12-25"]), "conservation"), ["escrow refund sent 2026-12-22 is after the deadline 2026-12-21"])

    def test_refund_without_dates_errors(self) -> None:
        q = quote(escrow={"balance": "10.00", "treatment": "refund"})
        self.assertEqual(errors(run(q), "conservation"), ["escrow refund needs payoff_paid_date and refund_sent_date"])

    def test_refund_with_escrow_line_errors(self) -> None:
        q = quote([line("escrow_credit", "-10.00")], escrow={"balance": "10.00", "treatment": "new_escrow"})
        self.assertEqual(errors(run(q), "conservation"), ["escrow new_escrow: no escrow line is allowed in the payoff"])

    def test_negative_balance_uses_shortage(self) -> None:
        q = quote([line("escrow_shortage", "50.00")], escrow={"balance": "-50.00", "treatment": "netted"})
        self.assertEqual(errors(run(q), "conservation"), [])

    def test_principal_must_equal_upb(self) -> None:
        q = quote()
        q["lines"][0]["amount"] = "249999.00"
        q["stated_total"] = "250844.89"
        self.assertEqual(len(errors(run(q), "conservation")), 1)
        self.assertIn("principal", errors(run(q), "conservation")[0])


class Fees(unittest.TestCase):
    def test_late_fee_at_cap_passes(self) -> None:
        q = quote([line("late_fee", "75.00", occurrences=2, cap_each="37.50")])
        self.assertEqual(texts(run(q), "fees"), [])

    def test_late_fee_over_cap_errors(self) -> None:
        q = quote([line("late_fee", "80.00", occurrences=2, cap_each="37.50")])
        self.assertEqual(errors(run(q), "fees"), ["lines[2] late_fee 80.00 exceeds the note: cap 75.00"])

    def test_late_fee_zero_occurrences_errors(self) -> None:
        q = quote([line("late_fee", "75.00", occurrences=0, cap_each="37.50")])
        self.assertEqual(errors(run(q), "fees"), ["lines[2] late_fee needs occurrences of at least 1"])

    def test_late_fee_without_cap_errors(self) -> None:
        q = quote([line("late_fee", "75.00", occurrences=2)])
        self.assertEqual(errors(run(q), "fees"), ["lines[2] late_fee 75.00 exceeds the note: no cap_each"])

    def test_service_fee_label_warns(self) -> None:
        q = quote([line("other_fee", "10.00", description="Service Fee")])
        self.assertEqual(texts(run(q), "fees", "warning"), ["lines[2] other_fee has a vague label; itemize it"])
        self.assertEqual(errors(run(q), "fees"), [])

    def test_itemized_other_fee_passes(self) -> None:
        q = quote([line("other_fee", "10.00", description="overnight courier")])
        self.assertEqual(texts(run(q), "fees"), [])

    def test_advance_without_date_errors(self) -> None:
        q = quote([line("corporate_advance", "30.00", description="inspection")])
        self.assertEqual(errors(run(q), "fees"), ["lines[2] corporate_advance needs a description and a date"])

    def test_advance_without_description_errors(self) -> None:
        q = quote([line("corporate_advance", "30.00", date="2026-10-15")])
        self.assertEqual(len(errors(run(q), "fees")), 1)

    def test_empty_basis_errors(self) -> None:
        q = quote([line("recording_fee", "40.00", basis="")])
        self.assertEqual(errors(run(q), "fees"), ["lines[2] recording_fee has no basis"])

    def test_payoff_statement_fee_warns(self) -> None:
        q = quote([line("payoff_statement_fee", "25.00")])
        self.assertEqual(texts(run(q), "fees", "warning"), ["lines[2] payoff_statement_fee: authorization disputed; see CFPB Salom amicus"])


class Calendar(unittest.TestCase):
    def test_add_months_clamps(self) -> None:
        self.assertEqual(calc.add_months(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(calc.add_months(date(2026, 11, 15), 2), date(2027, 1, 15))

    def test_next_first(self) -> None:
        self.assertEqual(calc.next_first(date(2026, 11, 20)), date(2026, 12, 1))
        self.assertEqual(calc.next_first(date(2026, 12, 1)), date(2026, 12, 1))
        self.assertEqual(calc.next_first(date(2026, 12, 31)), date(2027, 1, 1))



class BadInput(unittest.TestCase):
    def test_invalid_json(self) -> None:
        self.assertEqual(bad_input("{"), "invalid JSON")

    def test_top_level_list(self) -> None:
        self.assertEqual(bad_input("[]"), "top level must be an object")

    def test_missing_accrual_end(self) -> None:
        q = quote()
        del q["accrual_end"]
        self.assertEqual(bad_input(doc_text([q])), "quote q1: missing key accrual_end")

    def test_unknown_basis(self) -> None:
        self.assertIn("basis must be one of", bad_input(doc_text([quote(basis="actual")])))

    def test_funds_before_lpi(self) -> None:
        self.assertEqual(bad_input(doc_text([quote(funds_date="2026-10-31")])), "quote q1: funds_date is before lpi_date")

    def test_negative_upb(self) -> None:
        self.assertEqual(bad_input(doc_text([quote(upb="-1.00")])), "quote q1.upb must not be negative")

    def test_unknown_loan_type(self) -> None:
        self.assertIn("loan_type must be one of", bad_input(doc_text([quote(loan_type="usda")])))

    def test_unparseable_date(self) -> None:
        self.assertEqual(bad_input(doc_text([quote(lpi_date="2026-02-30")])), "quote q1.lpi_date is not an ISO date")

    def test_fha_needs_closing_date(self) -> None:
        self.assertEqual(bad_input(doc_text([quote(loan_type="fha")])), "quote q1: missing key fha_closing_date")

    def test_fraction_is_rejected(self) -> None:
        self.assertEqual(bad_input(doc_text([quote()]).replace('"250000.00"', "250000.5", 1)), "invalid JSON")

    def test_unknown_line_code(self) -> None:
        q = quote([line("tip", "1.00")])
        self.assertIn("code must be one of", bad_input(doc_text([q])))

    def test_empty_quotes_rejected(self) -> None:
        self.assertEqual(bad_input(doc_text([])), "quotes must hold 1 to 100 quotes")

    def test_date_out_of_range(self) -> None:
        self.assertEqual(bad_input(doc_text([quote(lpi_date="9999-12-31")])), "quote q1.lpi_date must be in the years 1900 to 2100")

    def test_amount_out_of_range(self) -> None:
        self.assertEqual(bad_input(doc_text([quote(upb="9" * 30)])), "quote q1.upb is out of range")



class Cli(unittest.TestCase):
    def test_valid_sample_exits_0(self) -> None:
        code, out, err = cli_run([sample("valid.json")])
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("files: 1, quotes: 4, errors: 0, warnings: 1" + NL))

    def test_fail_sample_exits_1(self) -> None:
        code, out, err = cli_run([sample("fail.json")])
        self.assertEqual((code, err), (1, ""))
        self.assertTrue(out.endswith("files: 1, quotes: 10, errors: 12, warnings: 1" + NL))

    def test_unknown_flag_exits_2(self) -> None:
        self.assertEqual(cli_run(["--bogus", sample("valid.json")]), (2, "", "error: expected [--json] FILE..." + NL))

    def test_no_files_exits_2(self) -> None:
        self.assertEqual(cli_run([]), (2, "", "error: expected [--json] FILE..." + NL))

    def test_missing_file_exits_2(self) -> None:
        code, out, err = cli_run([sample("nope.json")])
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.endswith(": cannot read the file" + NL))

    def test_all_files_are_read_before_printing(self) -> None:
        code, out, err = cli_run([sample("valid.json"), sample("nope.json")])
        self.assertEqual((code, out), (2, ""))

    def test_json_output_parses(self) -> None:
        code, out, err = cli_run(["--json", sample("fail.json")])
        data = json.loads(out)
        self.assertEqual((code, data["errors"], data["warnings"], len(data["quotes"])), (1, 12, 1, 10))
        self.assertEqual(data["quotes"][0]["id"], "late-send")

    def test_finding_line_format(self) -> None:
        out = cli_run([sample("fail.json")])[1]
        self.assertIn(sample("fail.json") + ":late-send send-by error: sent 2026-12-04 is after the deadline 2026-12-03" + NL, out)

    def test_samples_are_ascii_with_final_newline(self) -> None:
        for name in ("valid.json", "fail.json"):
            with open(sample(name), "rb") as fh:
                raw = fh.read()
            self.assertTrue(raw.endswith(b"}" + bytes([10])))
            raw.decode("ascii")


if __name__ == "__main__":
    unittest.main()
