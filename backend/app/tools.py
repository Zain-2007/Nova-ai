"""Allowlisted numerical tools. Accept typed values or bounded arithmetic."""

import ast
import json
import operator
import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from zoneinfo import ZoneInfo
from datetime import datetime

D = Decimal
NUMBER = r"(?<!\w)\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<!\w)\d+(?:\.\d+)?"
NUMBER_RE = re.compile(NUMBER)
FRACTION = re.compile(r"(\d+)\s*(/|of|out of|mein se|میں سے)\s*(\d+)", re.I)
ISO = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")

POLICY = {
    "merit": "NOVA-0001", "gpa": "NOVA-0002", "attendance": "NOVA-0003",
    "refund": "NOVA-0004", "library_fine": "NOVA-0005", "scholarship": "NOVA-0006",
    "admission_charges": "NOVA-0007", "deadline": "NOVA-0008",
}

OPERATIONS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod
}


def fmt(value):
    rounded = D(value).quantize(D(".01"), rounding=ROUND_HALF_UP)
    return f"{rounded:,.2f}".removesuffix(".00").rstrip("0") if rounded % 1 else f"{rounded:,.0f}"


def number(value):
    value = D(str(value).replace(",", ""))
    if not value.is_finite() or abs(value) > 10**10:
        raise ValueError("Number outside supported range")
    return value


def calc(expression):
    if len(expression) > 100:
        raise ValueError("Expression too long")
    tree = ast.parse(expression.replace("×", "*").replace("÷", "/").replace("^", "**").strip(), mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 35:
        raise ValueError("Expression too complex")

    def compute(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return number(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            val = compute(node.operand)
            return -val if isinstance(node.op, ast.USub) else val
        if isinstance(node, ast.BinOp) and type(node.op) in OPERATIONS:
            left, right = compute(node.left), compute(node.right)
            if isinstance(node.op, ast.Pow) and (right != right.to_integral_value() or abs(right) > 10):
                raise ValueError("Exponent outside supported range")
            return number(OPERATIONS[type(node.op)](left, right))
        raise ValueError("Only numeric arithmetic is supported")

    return compute(tree.body)


def values(row):
    raw = row.get("values") or {}
    return json.loads(raw) if isinstance(raw, str) else raw


def outcome(tool, steps, records=(), status="answered"):
    return {"status": status, "tool": {"name": tool, "status": "completed" if status == "answered" else "needs_input", "steps": steps}, "records": list(records)}


def policy_result(tool, rows, steps, more=(), status="answered"):
    return outcome(tool, steps, [rows[POLICY[tool]], *more] if POLICY[tool] in rows else list(more), status)


def clean_math(text):
    candidate = re.sub(r"^(?:what(?:'s| is)|calculate|compute|evaluate|solve|find|حساب کریں)\s+", "", text.strip(), flags=re.I)
    candidate = candidate.rstrip("?.= ")
    candidate = re.sub(r"(\d),(?=\d{3}\b)", r"\1", candidate)
    if re.fullmatch(r"[\d .()+*/%^×÷-]+", candidate) and re.search(r"[+*/%^×÷-]", candidate):
        return candidate
    return None


def try_tools(question, rows, candidates=()):
    q = question.casefold()
    equation = clean_math(question)
    if equation is not None:
        try:
            return outcome("arithmetic", [f"{equation} = {fmt(calc(equation))}"])
        except (ValueError, SyntaxError, ArithmeticError):
            return outcome("arithmetic", ["Please provide a valid arithmetic expression."], status="clarification")
    if re.search(r"total|first.semester|combined|together|plus|\bکل\b|jama|mila kar|ملا کر", q) and re.search(r"tuition|fee|فیس", q):
        record = next((row for row in candidates if values(row).get("tuition_pkr")), None)
        charge = rows.get(POLICY["admission_charges"])
        if record and charge:
            fee = number(values(record)["tuition_pkr"])
            admission = number(values(charge)["admission_charge_pkr"])
            return policy_result("admission_charges", rows, [f"PKR {fmt(fee)} tuition + PKR {fmt(admission)} admission = PKR {fmt(fee + admission)}."], [record])
    nums = [number(match[0]) for match in NUMBER_RE.finditer(q)]
    if not nums:
        if re.fullmatch(r"(?:what is (?:the )?)?(?:minimum attendance(?: requirement)?|attendance requirement)\s*[?.]*", q):
            rule = rows.get(POLICY["attendance"])
            if rule:
                return outcome("academic_policy_lookup", [rule["content"]], [rule])
        return None
    if re.search(r"\b(?:attendance|hazri|haazri)\b|حاضری", q) and re.search(r"attend|class|session|حاضری|کلاس|hazri", q):
        pair = FRACTION.search(q)
        if pair or (len(nums) == 2 and re.search(r"class|session|کلاس", q)):
            attended, total = (D(pair[1]), D(pair[3])) if pair else nums
            if pair and pair[2] in ("mein se", "میں سے") and attended > total:
                attended, total = total, attended
            rule = rows.get(POLICY["attendance"])
            if rule and 0 <= attended <= total and total > 0:
                threshold = number(values(rule).get("minimum_attendance_percent", 75))
                rate = attended * 100 / total
                return policy_result("attendance", rows, [
                    f"{fmt(attended)} ÷ {fmt(total)} × 100 = {fmt(rate)}%.",
                    f"Minimum required: {fmt(threshold)}%. " + ("Requirement met." if rate >= threshold else "Requirement missed."),
                ])
    if re.search(r"\b(?:library|loan|book|jurmana)\b|لائبریری|کتاب", q) and re.search(r"\b(?:fine|late|overdue|jurmana)\b|جرمانہ", q):
        day = re.search(r"(\d+)\s*(?:calendar\s+)?(?:days?|din|دن)\b", q)
        rule = rows.get(POLICY["library_fine"])
        if day and rule:
            count = number(day[1])
            rate = number(values(rule).get("fine_pkr_per_day", 25))
            return policy_result("library_fine", rows, [f"{fmt(count)} overdue days × PKR {fmt(rate)} = PKR {fmt(count * rate)}."])
    if re.search(r"\b(?:refund|wapsi|reimbursement)\b|واپسی", q):
        day = re.search(r"(?:day\s+(\d+)|(\d+)\s*(?:teaching\s+)?(?:days?|din|دن)\b)", q)
        rule = rows.get(POLICY["refund"])
        if day and rule:
            count = number(day[1] or day[2])
            amount = next((n for n in nums if n >= 1000), None)
            tuition_record = next((row for row in candidates if values(row).get("tuition_pkr")), None)
            if amount is None and tuition_record:
                amount = number(values(tuition_record)["tuition_pkr"])
            brackets = values(rule).get("refund_windows", [[10, 100], [15, 80], [20, 60]])
            if not isinstance(brackets, list) or not all(isinstance(item, list) and len(item) == 2 for item in brackets):
                brackets = [[10, 100], [15, 80], [20, 60]]
            rate = next((number(pct) for end, pct in brackets if 1 <= count <= number(end)), number(values(rule).get("after_20_percent", 0)))
            if count < 1:
                return policy_result("refund", rows, ["Which teaching day did you withdraw on?"], status="clarification")
            if amount is not None:
                return policy_result("refund", rows, [
                    f"Tuition refund rate on teaching day {fmt(count)}: {fmt(rate)}%.",
                    f"PKR {fmt(amount)} × {fmt(rate)}% = PKR {fmt(amount * rate / 100)}.",
                ], [tuition_record] if tuition_record else [])
            return policy_result("refund", rows, [f"Day {fmt(count)} qualifies for a {fmt(rate)}% tuition refund. What amount of tuition was paid?"], status="clarification")
    if re.search(r"\b(?:scholarship|wazifa)\b|وظیف", q) and ("%" in q or "merit" in q or "میرٹ" in q):
        rule = rows.get(POLICY["scholarship"])
        percentages = [number(match[0]) for match in re.finditer(r"(?:\d+(?:\.\d+)?)(?=\s*%)", q)]
        if rule and len(percentages) == 1 and 0 <= percentages[0] <= 100:
            merit = percentages[0]
            minimum = number(values(rule).get("merit_minimum_percent", 85))
            waiver = number(values(rule).get("waiver_percent", 50))
            result = f"Meets the merit requirement for the {fmt(waiver)}% tuition waiver." if merit >= minimum else "Below the scholarship threshold."
            steps = [f"Merit {fmt(merit)}% compared with the {fmt(minimum)}% minimum. {result}"]
            tuition = next((n for n in nums if n >= 1000), None)
            if tuition is not None and merit >= minimum:
                steps += [f"PKR {fmt(tuition)} × {fmt(waiver)}% = PKR {fmt(tuition * waiver / 100)} waived.",
                          f"Remaining tuition: PKR {fmt(tuition * (100 - waiver) / 100)}."]
            steps.append(rule["conditions"])
            return policy_result("scholarship", rows, steps)
    if re.search(r"\b(?:gpa|cgpa)\b|جی پی اے", q):
        pairs = re.findall(r"(\d+(?:\.\d+)?)\s*(?:points?\s*)?(?:×|x|at|for|with|over)\s*(\d+)\s*(?:credits?|cr)\b", q)
        if not pairs:
            pairs = [(grade, credit) for credit, grade in re.findall(r"(\d+)\s*(?:credits?|cr)\s*(?:at|×|x|with)\s*(\d+(?:\.\d+)?)", q)]
        if not pairs and re.search(r"credits?\s*,\s*grade points", q):
            pairs = [(grade, credit) for credit, grade in re.findall(r"\(\s*(\d+)\s*,\s*(\d+(?:\.\d+)?)\s*\)", q)]
        if not pairs:
            pairs = [(grade, credit) for credit, grade in re.findall(r"(\d+)\s*(?:credits?|کریڈٹ)\s*(?:ke|ka|کے|کے لیے)\s*(\d+(?:\.\d+)?)", q)]
        if not pairs and "کریڈٹ" in q:
            pairs = [(grade, credit) for credit, grade in re.findall(r"(\d+)\s*(?:کریڈٹ\s*)?پر\s*(\d+(?:\.\d+)?)", q)]
        pairs = [(number(grade), number(credit)) for grade, credit in pairs]
        if pairs and all(0 <= grade <= 4 and 1 <= credit <= 30 for grade, credit in pairs):
            numerator = sum(grade * credit for grade, credit in pairs)
            denominator = sum(credit for _, credit in pairs)
            return policy_result("gpa", rows, [
                " + ".join(f"({fmt(grade)} × {fmt(credit)})" for grade, credit in pairs) + f" = {fmt(numerator)} grade points.",
                f"{fmt(numerator)} ÷ {fmt(denominator)} credits = {(numerator / denominator).quantize(D('.01'), rounding=ROUND_HALF_UP):.2f} GPA.",
            ])
    if re.search(r"\b(?:merit|aggregate)\b|میرٹ", q) and len(nums) == 3 and all(0 <= n <= 100 for n in nums):
        if POLICY["merit"] in rows:
            inputs = {}
            for field, label in (("ssc", r"(?:\bssc\b|ایس ایس سی)"), ("hssc", r"(?:\bhssc\b|ایچ ایس ایس سی)"), ("entry_test", r"(?:\b(?:entry )?test\b|امتحان)")):
                match = re.search(label + r"\s*(?:is|=|:|score(?:\s+of)?)?\s*(\d+(?:\.\d+)?)", q)
                if match:
                    inputs[field] = number(match[1])
            if len(inputs) == 3:
                rule = values(rows[POLICY["merit"]])
                weights = {name: number(rule.get(f"{name}_weight", default)) for name, default in (("ssc", 30), ("hssc", 40), ("entry_test", 30))}
                merit = sum(weights[name] * value / 100 for name, value in inputs.items())
                return policy_result("merit", rows, [" + ".join(f"{fmt(inputs[name])}% × {fmt(weights[name])}%" for name in inputs) + f" = {fmt(merit)}% merit."])
    if re.search(r"deadline|late|before|after|date|تاریخ|tareekh|پہلے|بعد", q):
        dates = ISO.findall(q)
        rule = rows.get(POLICY["deadline"])
        if len(dates) == 2:
            first, second = (date.fromisoformat(d) for d in dates)
            delta = (first - second).days
            word = "after" if delta > 0 else "before"
            return outcome("date_comparison", [f"{first} is {abs(delta)} days {word} {second}." if delta else "The dates are the same."])
        if len(dates) == 1 and rule and re.search(r"spring|application|apply|داخلہ|بہار|درخواست", q):
            deadline = date.fromisoformat(values(rule).get("application_deadline", "2027-01-18"))
            submitted = date.fromisoformat(dates[0])
            delta = (deadline - submitted).days
            comparison = f"{abs(delta)} days {'before' if delta > 0 else 'after'} the deadline." if delta else "On the deadline."
            return policy_result("deadline", rows, [f"{submitted} compared with the inclusive deadline of {deadline}. {comparison}",
                                                       "On time." if submitted <= deadline else "Past the deadline."])
    return None


def today():
    return datetime.now(ZoneInfo("Asia/Karachi")).date().isoformat()

