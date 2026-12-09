import csv
import re
import xml.etree.ElementTree as ET

from pathlib import Path


output = Path("evidence/blackbox")

rules = [
    ("WEB-003", "Baseline", "No previous booking", 303),
    ("WEB-004", "D4", "Overlapping pending", 409),
    ("WEB-009", "D3", "Cancelled slot reused", 303),
    ("DT-001", "D2", "Adjacent time", 303),
    ("DT-002", "D1", "Different room", 303),
    ("DT-003", "D1", "Different date", 303),
    ("DT-004", "D4", "Overlapping approved", 409),
    ("DT-005", "D3", "Overlapping rejected", 303),
]

tree = ET.parse(output / "decision_table.xml")
results = {}

for case in tree.findall(".//testcase"):
    name = case.attrib["name"]

    match = re.search(
        r"(WEB|DT)[_-](\d{3})",
        name,
    )

    if not match:
        continue

    test_id = f"{match.group(1)}-{match.group(2)}"

    assert test_id not in results, test_id

    passed = all(
        case.find(tag) is None
        for tag in ("failure", "error", "skipped")
    )

    results[test_id] = passed

expected_ids = {row[0] for row in rules}

assert set(results) == expected_ids, results

rows = []
covered = set()
passed_rules = set()

print("StudyRoom | Decision table testing")
print("Requirement: FR-09")
print()

print(
    f"{'Test ID':<10}"
    f"{'Rule':<11}"
    f"{'Scenario':<27}"
    f"{'HTTP':>6}"
    f"{'Result':>9}"
)

for test_id, rule, scenario, http in rules:
    passed = results[test_id]

    if rule != "Baseline":
        covered.add(rule)

        if passed:
            passed_rules.add(rule)

    row = {
        "test_id": test_id,
        "rule": rule,
        "scenario": scenario,
        "expected_http": http,
        "result": "PASS" if passed else "FAIL",
    }

    rows.append(row)

    print(
        f"{test_id:<10}"
        f"{rule:<11}"
        f"{scenario:<27}"
        f"{http:>6}"
        f"{row['result']:>9}"
    )

with (output / "decision_table.csv").open(
    "w", encoding="utf-8", newline=""
) as f:
    writer = csv.DictWriter(
        f, fieldnames=list(rows[0])
    )

    writer.writeheader()
    writer.writerows(rows)

passed = sum(results.values())
total = len(results)
total_rules = 4

print()
print(f"Executed tests: {total}")
print(f"Passed tests: {passed}/{total}")
print(f"Pass rate: {100*passed/total:.2f}%")

print(
    f"Reduced decision rule coverage: "
    f"{len(covered)}/{total_rules} = "
    f"{100*len(covered)/total_rules:.2f}%"
)

print(
    f"Rules with passing tests: "
    f"{len(passed_rules)}/{total_rules}"
)

assert passed == total
assert covered == {"D1", "D2", "D3", "D4"}

print("Decision table verification: PASS")
