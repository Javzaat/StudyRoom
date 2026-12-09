import ast
import csv
import re
import xml.etree.ElementTree as ET

from pathlib import Path

output = Path("evidence/blackbox")

files = [
    "test_booking_policy.py",
    "test_booking_validation.py",
    "test_booking_request.py",
    "test_booking_state.py",
]

groups = {
    "test_individual_duration": "EP / BVA",
    "test_group_duration": "EP / BVA",
    "test_invalid_duration_type": "EP",
    "test_booking_overlap": "Overlap testing",
    "test_invalid_time_interval": "EP",
    "test_booking_request": "Input validation",
    "test_booking_state_transition": "State transition",
}

results = {}

tree = ET.parse(output / "regression.xml")

for case in tree.findall(".//testcase"):
    match = re.search(r"\bUT-\d{3}\b", case.attrib["name"])

    if match:
        test_id = match.group()

        assert test_id not in results

        results[test_id] = (
            "PASS"
            if all(
                case.find(tag) is None
                for tag in ("failure", "error", "skipped")
            )
            else "FAIL"
        )

rows = []

for filename in files:
    path = Path("tests/unit") / filename
    tree = ast.parse(path.read_text(encoding="utf-8"))

    for function in tree.body:
        if not isinstance(function, ast.FunctionDef):
            continue

        if function.name not in groups:
            continue

        for decorator in function.decorator_list:
            if not isinstance(decorator, ast.Call):
                continue

            if ast.unparse(decorator.func) != "pytest.mark.parametrize":
                continue

            names = [
                name.strip()
                for name in ast.literal_eval(
                    decorator.args[0]
                ).split(",")
            ]

            for param in decorator.args[1].elts:
                test_id = next(
                    ast.literal_eval(kw.value)
                    for kw in param.keywords
                    if kw.arg == "id"
                )

                values = {
                    name: ast.unparse(value)
                    for name, value in zip(
                        names, param.args
                    )
                }

                expected = values.pop("expected", None)

                if function.name == "test_invalid_duration_type":
                    expected = "False"

                elif function.name == "test_invalid_time_interval":
                    expected = "ValueError"

                elif (
                    function.name == "test_booking_state_transition"
                    and expected == "None"
                ):
                    expected = "ValueError: INVALID_TRANSITION"

                rows.append({
                    "test_id": test_id,
                    "method": groups[function.name],
                    "source": str(path),
                    "function": function.name,
                    "input": "; ".join(
                        f"{k}={v}" for k, v in values.items()
                    ),
                    "expected": expected,
                    "result": results[test_id],
                })

rows.sort(key=lambda row: row["test_id"])

expected_ids = {
    f"UT-{i:03d}" for i in range(1, 80)
}

assert len(rows) == 79
assert {r["test_id"] for r in rows} == expected_ids
assert set(results) == expected_ids

with (output / "test_design_cases.csv").open(
    "w", encoding="utf-8-sig", newline=""
) as f:
    writer = csv.DictWriter(
        f, fieldnames=list(rows[0])
    )

    writer.writeheader()
    writer.writerows(rows)

passed = sum(r["result"] == "PASS" for r in rows)

print("StudyRoom | Black-box test design register")
print(f"Test cases extracted: {len(rows)}")
print(f"Unique test IDs: {len(expected_ids)}")
print(f"Passed: {passed}/{len(rows)}")
print(f"Pass rate: {100*passed/len(rows):.2f}%")
print("Evidence: test_design_cases.csv")

assert passed == 79
