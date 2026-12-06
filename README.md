# payoff-quote-check

Check mortgage payoff quote calculations in local JSON files.

[![Checks](https://github.com/bde-labs/payoff-quote-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/payoff-quote-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen) ![License](https://img.shields.io/badge/license-MIT-blue)

## Quickstart

From a checkout, run the sample:

```sh
python3 -B -m payoff_quote_check samples/valid.json
```

The final output line is:

```text
files: 1, quotes: 4, errors: 0, warnings: 1
```

Run against your own file with:

```sh
uvx --from git+https://github.com/bde-labs/payoff-quote-check payoff-quote-check FILE.json
pipx install git+https://github.com/bde-labs/payoff-quote-check
payoff-quote-check FILE.json
```

## Contributing

Report issues at https://github.com/bde-labs/payoff-quote-check/issues and discuss changes at https://github.com/bde-labs/payoff-quote-check/discussions.

An offline engineering demo that rechecks made-up mortgage payoff quotes: the send-by date, the interest, the totals and the fees. It reads JSON files and writes nothing.

**This is a demo on made-up data. It is not legal or financial advice and not a servicing system.** The inclusive or exclusive accrual end and the rounding order are declared conventions. "Reasonable time" under the carve-outs (bankruptcy, foreclosure, reverse mortgage, shared appreciation, disaster) is not judged. Fannie Mae Servicing Guide F-1-09's FHA end-of-month row conflicts with 24 CFR 203.558(a) for FHA loans closed on or after 2015-01-21; the tool follows 203.558.

## Run it

```
python3 -B -m payoff_quote_check [--json] FILE...
bash check
```

Each file is UTF-8 JSON, at most 200,000 bytes: `servicer_calendar` (`open_weekdays`, Monday = 0, and `closed_dates`), `reg_x_holidays` and 1 to 100 `quotes`. A quote has `id`, `loan_type` (`conventional`, `va`, `fha`), `fha_closing_date` (required for `fha`), `fha_pre2015_notice_given`, `upb`, `rate` (annual percent), `basis` (`365`, `360`, `366`, `fannie`), `lpi_date`, `funds_date`, `accrual_end`, `request` (`received_date`, `sent_date`, `carve_out`), `suspense_balance`, `escrow` (`balance`, `treatment`, `payoff_paid_date`, `refund_sent_date`), optional `error_notice`, `lines` and `stated_total`. Amounts are whole numbers or decimal strings. Output is one line per finding, `<file>:<id> <check-id> <severity>: <message>`, one `summary` line per quote, then a totals line. Exit 1 if any `error`, else 0; exit 2 with one `error:` line on stderr for invalid input.

## What it checks

- **send-by** (12 CFR 1026.36(c)(3); 1024.35(e)(3)(i)(A)): the payoff statement is due on the 7th servicer business day after the request (the servicer's own open weekdays and closed dates); a carve-out gives an `info` instead. An error notice must be answered by the 7th weekday after receipt, skipping `reg_x_holidays`.
- **interest** (Fannie Mae F-1-09; 24 CFR 203.558): UPB x rate x days / basis rounded half-up once; `fannie` is whole months at UPB x rate / 12 plus remaining days at 365. A figure that is the per diem rounded first gets an `info`; a figure that matches another basis is named. FHA loans closed on or after 2015-01-21 stop interest on the funds date; older FHA loans may charge to the next 1st only with the HUD notice.
- **conservation** (12 CFR 1026.36(c)(3); 1024.34(b)): the stated total equals the lines, the principal line equals the balance, suspense money is credited once, and escrow is either netted or refunded within 20 weekdays, never both.
- **fees** (CFPB Supervisory Highlights issues 24 and 33): every fee line has a basis, late fees stay within the note's cap, advances carry a description and a date, vague "service fee" labels and payoff-statement fees get a `warning`.

Sources: 12 CFR 1026.36 and 1024.35 and 24 CFR 203.558 on ecfr.gov; Fannie Mae Servicing Guide F-1-09 at guide-servicing.fanniemae.com.
