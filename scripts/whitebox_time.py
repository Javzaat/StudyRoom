import ast
import csv
import hashlib
import inspect
import json
import sys
import textwrap

from pathlib import Path

import coverage

from app.routes.booking import parse_time, BookingError


CASES = [
    ("WB-001", "09:00", 540),
    ("WB-002", "9:00", "INVALID_TIME"),
    ("WB-003", "24:00", "INVALID_TIME"),
    ("WB-004", "09:60", "INVALID_TIME"),
]

EXPECTED_SOURCE = '''
def parse_time(value):
    if not re.fullmatch(r"[0-9]{2}:[0-9]{2}", value):
        raise BookingError("INVALID_TIME")

    hour, minute = map(int, value.split(":"))

    if hour > 23 or minute > 59:
        raise BookingError("INVALID_TIME")

    return hour * 60 + minute
'''

EXPECTED_METRICS = [
    (4, 2, 3, 1),
    (5, 3, 4, 2),
    (6, 4, 5, 3),
    (6, 4, 6, 4),
]

DENOMINATORS = (6, 4, 6, 4)

METRICS = [
    "Statement",
    "Branch",
    "Condition",
    "Path",
]


def run_case(value, expected):
    try:
        actual = parse_time(value)
    except BookingError as exc:
        actual = str(exc)

    assert actual == expected, (value, expected, actual)

    return actual


def source_layout():
    lines, start = inspect.getsourcelines(parse_time)
    source = textwrap.dedent("".join(lines))

    tree = ast.parse(source)

    assert ast.dump(tree) == ast.dump(
        ast.parse(textwrap.dedent(EXPECTED_SOURCE))
    ), "Source changed: review the CFG first"

    first, assignment, second, final = tree.body[0].body

    nodes = [
        first,
        first.body[0],
        assignment,
        second,
        second.body[0],
        final,
    ]

    layout = {
        name: start + node.lineno - 1
        for name, node in zip(
            ["A", "E1", "PARSE", "BC", "E2", "RETURN"],
            nodes,
        )
    }

    return source, layout


def trace_case(case, layout):
    case_id, value, expected = case
    visited = []
    observed = {}

    def tracer(frame, event, arg):
        if frame.f_code is not parse_time.__code__:
            return None

        if event == "line":
            visited.append(frame.f_lineno)

            if frame.f_lineno == layout["BC"]:
                observed["hour"] = frame.f_locals["hour"]
                observed["minute"] = frame.f_locals["minute"]

        return tracer

    previous = sys.gettrace()
    sys.settrace(tracer)

    try:
        actual = run_case(value, expected)
    finally:
        sys.settrace(previous)

    executed = set(visited)

    assert layout["A"] in executed

    a = layout["E1"] in executed
    b = None
    c = None

    conditions = {("A", a)}
    decisions = {("D1", a)}

    if a:
        path = "P1"
        assert layout["PARSE"] not in executed
    else:
        assert layout["PARSE"] in executed
        assert layout["BC"] in executed

        b = observed["hour"] > 23
        conditions.add(("B", b))

        if not b:
            c = observed["minute"] > 59
            conditions.add(("C", c))

        decision = b or c is True
        decisions.add(("D2", decision))

        assert decision == (layout["E2"] in executed)
        assert (not decision) == (
            layout["RETURN"] in executed
        )

        if b:
            path = "P2"
        elif c:
            path = "P3"
        else:
            path = "P4"

    return {
        "id": case_id,
        "input": value,
        "expected": expected,
        "actual": actual,
        "lines": visited,
        "conditions": sorted(conditions),
        "decisions": sorted(decisions),
        "A": a,
        "B": b,
        "C": c,
        "path": path,
    }


def measure_coverage(cases, layout):
    filename = str(
        Path(inspect.getsourcefile(parse_time)).resolve()
    )

    cov = coverage.Coverage(
        branch=True,
        data_file=None,
        include=[filename],
    )

    cov.start()
    try:
        for _, value, expected in cases:
            run_case(value, expected)
    finally:
        cov.stop()

    data = cov.get_data()

    measured = [
        name for name in data.measured_files()
        if Path(name).resolve() == Path(filename)
    ]

    assert len(measured) == 1, measured
    filename = measured[0]

    lines = set(data.lines(filename) or [])
    arcs = set(data.arcs(filename) or [])

    targets = set(layout.values())

    branch_targets = {
        (layout["A"], layout["E1"]),
        (layout["A"], layout["PARSE"]),
        (layout["BC"], layout["E2"]),
        (layout["BC"], layout["RETURN"]),
    }

    return (
        len(lines & targets),
        len(arcs & branch_targets),
    )


def main():
    output = Path("evidence/whitebox")
    output.mkdir(parents=True, exist_ok=True)

    source, layout = source_layout()

    source_file = Path(inspect.getsourcefile(parse_time))

    source_hash = hashlib.sha256(
        source_file.read_bytes()
    ).hexdigest()

    (output / "parse_time_source.txt").write_text(
        source, encoding="utf-8"
    )

    traces = [
        trace_case(case, layout)
        for case in CASES
    ]

    rows = []

    print("StudyRoom | White-box coverage comparison")
    print("Function: parse_time()")
    print("CFG nodes: 9 | Edges: 11 | Complexity: 4")
    print()

    for trace in traces:
        print(
            trace["id"],
            repr(trace["input"]),
            "->", trace["actual"],
            "|", trace["path"],
            "| PASS"
        )

    print()
    print(
        f"{'Suite':<7}{'Tests':>6}"
        f"{'Statement':>13}{'Branch':>12}"
        f"{'Condition':>12}{'Path':>12}"
    )

    for count in range(1, 5):
        subset = traces[:count]

        lines = set()
        conditions = set()
        decisions = set()
        paths = set()

        for item in subset:
            lines.update(item["lines"])
            conditions.update(item["conditions"])
            decisions.update(item["decisions"])
            paths.add(item["path"])

        totals = (
            len(lines & set(layout.values())),
            len(decisions),
            len(conditions),
            len(paths),
        )

        assert totals == EXPECTED_METRICS[count - 1]

        measured = measure_coverage(
            CASES[:count], layout
        )

        assert measured == totals[:2], (
            measured, totals
        )

        percentages = [
            100 * n / d
            for n, d in zip(totals, DENOMINATORS)
        ]

        row = {
            "suite": f"S{count}",
            "tests": count,
        }

        for name, n, d, pct in zip(
            METRICS, totals,
            DENOMINATORS, percentages
        ):
            row[name.lower()] = f"{n}/{d}"
            row[name.lower() + "_pct"] = round(pct, 2)

        rows.append(row)

        print(
            f"S{count:<6}{count:>6}"
            + "".join(
                f"{pct:>11.2f}%"
                for pct in percentages
            )
        )

    with (output / "comparison.csv").open(
        "w", encoding="utf-8", newline=""
    ) as f:
        writer = csv.DictWriter(
            f, fieldnames=list(rows[0])
        )
        writer.writeheader()
        writer.writerows(rows)

    report = {
        "function": "app.routes.booking.parse_time",
        "source_sha256": source_hash,
        "layout": layout,
        "cfg": {
            "nodes": 9,
            "edges": 11,
            "components": 1,
            "complexity": 4,
        },
        "coverage_method": {
            "statement_branch":
                "Runtime trace and Coverage.py cross-check",
            "condition_path":
                "Runtime trace, observed locals and short-circuit semantics",
        },
        "cases": traces,
        "suites": rows,
    }

    (output / "comparison.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print()
    print("Coverage.py cross-check: 4/4 suites PASS")
    print("Condition and path audit: PASS")
    print("Evidence saved: comparison.csv, comparison.json")


if __name__ == "__main__":
    main()
