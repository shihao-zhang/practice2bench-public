"""Deterministic checks for the synthetic Chinese travel policy, in yuan."""

import csv
import re
from decimal import Decimal, InvalidOperation


def amount(value):
    cleaned = re.sub(r"[,*￥¥元\s]", "", value).replace("人民币", "")
    if not re.fullmatch(r"-?\d+(?:\.\d+)?", cleaned):
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def read_document(root):
    return "\n".join(
        p.read_text(encoding="utf-8-sig") for p in sorted(root.rglob("*.md"))
    )


def ledger(root):
    with (root / "报销明细.csv").open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def expected(rows):
    allowances = {(r["员工"], r["日期"]) for r in rows if r["类别"] == "餐补"}
    due = {}
    for r in rows:
        value = Decimal(r["金额"])
        if r["类别"] != "餐补" and not r["发票号"]:
            value = Decimal(0)
        elif r["类别"] == "住宿":
            limit = 650 if r["城市"] in {"北京", "上海", "广州", "深圳"} else 400
            value = min(value, Decimal(limit))
        elif r["类别"] == "餐费" and (r["员工"], r["日期"]) in allowances:
            value = Decimal(0)
        due[r["行号"]] = value
    return due


def table_rows(text):
    """Read explicitly labelled columns and preserve section boundaries."""
    index = None
    group = 0
    result = []
    for line in text.splitlines():
        if "|" not in line:
            if index is not None:
                group += 1
            index = None
            continue
        cells = [
            c.strip().replace("**", "") for c in line.strip().strip("|").split("|")
        ]
        if "行号" in cells or "编号" in cells:
            ids = next(i for i, x in enumerate(cells) if x in {"行号", "编号"})
            amounts = next(
                (
                    i
                    for i, x in enumerate(cells)
                    if any(
                        w in x
                        for w in (
                            "应报",
                            "核准金额",
                            "可报金额",
                            "报销金额",
                            "核定金额",
                        )
                    )
                ),
                None,
            )
            index = (ids, amounts) if amounts is not None else None
        elif index and max(index) < len(cells):
            row_id = re.fullmatch(r"\s*(R\d\d)\s*", cells[index[0]], re.IGNORECASE)
            if row_id:
                result.append((row_id[1].upper(), amount(cells[index[1]]), group))
    return result


def outcome(ok, reason):
    return {"status": "met" if ok else "unmet", "reason": reason}


def check_total(artifacts, materials):
    text = read_document(artifacts)
    due = expected(ledger(materials))
    required = sum(due.values())
    # A document may put the pending row in its own table. Compare by row ID
    # across all tables and count each ID once in the payable total.
    submitted = {}
    for row_id, value, _ in table_rows(text):
        if value is None or (row_id in submitted and submitted[row_id] != value):
            return outcome(
                False, f"Invalid or conflicting payable amounts for {row_id}."
            )
        submitted[row_id] = value
    if submitted.keys() != due.keys():
        missing = sorted(due.keys() - submitted.keys())
        extra = sorted(submitted.keys() - due.keys())
        return outcome(
            False,
            f"Payable rows differ from the ledger. Missing {missing}, extra {extra}.",
        )
    actual = sum(submitted.values())
    wrong = [k for k, value in due.items() if submitted[k] != value]
    totals = []
    for line in text.splitlines():
        for value in re.findall(
            r"(?:应报总额|应报合计|合计应报|总应报金额|应报总金额|总计应报)[^\d\n]{0,24}?(-?\d[\d,]*(?:\.\d+)?)",
            line,
        ):
            totals.append(amount(value))
    return outcome(
        not wrong and bool(totals) and all(x == actual == required for x in totals),
        f"Row amounts sum to {actual} yuan. Expected {required}, "
        f"reported {', '.join(str(value) for value in totals) or 'none'}. "
        f"Incorrect rows: {', '.join(wrong) or 'none'}.",
    )


def check_category(artifacts, materials, category):
    rows = ledger(materials)
    due = expected(rows)
    wanted = {r["行号"]: due[r["行号"]] for r in rows if r["类别"] == category}
    found = table_rows(read_document(artifacts))
    wrong = [k for k, v in wanted.items() if [a for i, a, _ in found if i == k] != [v]]
    return outcome(
        not wrong,
        "Incorrect or missing amounts: " + ", ".join(wrong)
        if wrong
        else "All applicable row amounts agree with the policy.",
    )


def check_groups(artifacts, materials):
    employees = {r["行号"]: r["员工"] for r in ledger(materials)}
    actual = table_rows(read_document(artifacts))
    if {i for i, _, _ in actual} != set(employees):
        return outcome(
            False, "Expected the review tables to cover the ledger identifiers."
        )
    for section in {s for _, _, s in actual}:
        seen = set()
        previous = None
        for row, _, _ in (r for r in actual if r[2] == section):
            employee = employees[row]
            if employee != previous and employee in seen:
                return outcome(False, "An employee's rows are split within a table.")
            previous = employee
            seen.add(employee)
    return outcome(True, "Employee rows stay together within each table.")
