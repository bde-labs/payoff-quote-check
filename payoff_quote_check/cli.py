import json
import sys
from typing import Any, Dict, List

from .checks import audit_quote, summary
from .load import load_file
from .model import Finding, InputError

NL = chr(10)


def main(argv: List[str]) -> int:
    as_json = False
    paths: List[str] = []
    for a in argv:
        if a == "--json" and not as_json:
            as_json = True
        elif a.startswith("--") or not a:
            sys.stderr.write("error: expected [--json] FILE..." + NL)
            return 2
        else:
            paths.append(a)
    if not paths:
        sys.stderr.write("error: expected [--json] FILE..." + NL)
        return 2
    docs = []
    for p in paths:
        try:
            docs.append(load_file(p))
        except InputError as exc:
            sys.stderr.write("error: " + p + ": " + str(exc) + NL)
            return 2
    errors = warnings = quotes = 0
    shown: List[Dict[str, Any]] = []
    lines: List[str] = []
    for doc in docs:
        for q in doc.quotes:
            quotes += 1
            found: List[Finding] = audit_quote(doc, q)
            errors += sum(1 for f in found if f.severity == "error")
            warnings += sum(1 for f in found if f.severity == "warning")
            for f in found:
                lines.append(doc.path + ":" + f.quote + " " + f.check + " " + f.severity + ": " + f.message)
            lines.append(doc.path + ":" + q.id + " summary: " + summary(doc, q))
            shown.append({"file": doc.path, "id": q.id, "summary": summary(doc, q), "findings": [vars(f) for f in found]})
    if as_json:
        print(json.dumps({"quotes": shown, "errors": errors, "warnings": warnings}, sort_keys=True))
    else:
        for line in lines:
            print(line)
        print("files: " + str(len(docs)) + ", quotes: " + str(quotes) + ", errors: " + str(errors) + ", warnings: " + str(warnings))
    return 1 if errors else 0


def main_cli() -> int:
    import sys
    return main(sys.argv[1:])
