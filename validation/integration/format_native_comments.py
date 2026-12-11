# Copyright (c) 2023-present Matt Kaes and contributors

"""Compare native comment review with the reviewed corpus and larger inputs."""

from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def invoke(helper, requests):
    result = subprocess.run(
        [str(helper)],
        input="".join(json.dumps(request) + "\n" for request in requests),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    rows = [json.loads(line) for line in result.stdout.splitlines()]
    assert len(rows) == len(requests)
    return rows


def compare(expected, actual, name):
    if isinstance(expected, list):
        assert len(expected) == len(actual), (name, expected, actual)
        for index, (wanted, observed) in enumerate(zip(expected, actual)):
            compare(wanted, observed, f"{name}/{index}")
        return

    wanted = Counter(
        (signal["name"], signal["points"]) for signal in expected["signals"]
    )
    observed = Counter(
        (signal["name"], signal["points"]) for signal in actual["signals"]
    )
    assert (expected["score"], expected["decision"], expected["line"], wanted) == (
        actual["score"],
        actual["decision"],
        actual["line"],
        observed,
    ), (name, expected, actual)


def corpus_cases():
    rows = [
        json.loads(line)
        for line in Path("validation/data/comment_quality/corpus.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    originals = {row["id"]: row for row in rows if "comment" in row or "source" in row}
    assert len(rows) == 180
    for entry in rows:
        row = entry
        if "base" in row:
            row = dict(
                row,
                comment=originals[row["base"]]["comment"].replace(
                    row["replace"], row["with"]
                ),
            )
        elif "comment" not in row and "source" not in row:
            row = originals[row["id"]]

        request = (
            {"source": row["source"], "path": row["path"]}
            if "source" in row
            else {"comment": row["comment"]}
        )
        yield entry["id"], request
        if "attached" in row:
            yield entry["id"] + "/context", {
                "comment": row["comment"],
                "attached": row["attached"],
                "path": row.get("path", "source/perimortem/memory/dynamic/vector.hpp"),
            }


def extraction_cases():
    sources = [
        "// One comment.\n// Another line.\nauto use() -> void {}\n",
        "// Copies bytes between ranges that do not overlap.\nstatic inline void* copy(void* destination, const void* source, unsigned count) { return destination; }\n",
        "// Moves bytes between ranges that may overlap.\nstatic inline void* move(void* destination, const void* source, unsigned count) { return destination; }\n",
        "// Reports whether two byte ranges have the same contents.\nstatic inline unsigned compare(const void* left, const void* right, unsigned count) { return 0; }\n",
        'const char* text = R"tag(// borrowed\n/* fake */ class Value {})tag";\n// The caller retains the source until transfer returns.\nauto use() -> void {}\n',
        "/* The buffer must remain available until transfer returns. */\nauto use() -> void {}\n",
        "#if 0\n// This helper provides robust state-handling.\nauto inactive() -> void {}\n#endif\n",
        "#pragma once\nclass Value { public: explicit Value(int input); };\n",
        "// An unrelated heading.\nnamespace Scope {\nclass Value {};\n}\n",
        "// UTF-8 input preserves naïve and 日本語 as authored text.\nauto use() -> void {}\n",
        "// "
        + ("The caller keeps the buffer available until transfer returns. " * 2000)
        + "\nauto use() -> void {}\n",
    ]
    for index, source in enumerate(sources):
        yield f"extraction/{index}", {
            "source": source,
            "path": "source/perimortem/value.hpp",
        }


def regressions(helper):
    cases = list(corpus_cases()) + list(extraction_cases())
    expected = [
        json.loads(line)
        for line in Path("validation/data/comment_quality/native.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert len(cases) == len(expected)
    requests = []
    for (name, request), record in zip(cases, expected):
        assert name == record["id"], name
        requests.append(request)

    actual = invoke(helper, requests)
    for record, observed in zip(expected, actual):
        compare(record["verdict"], observed, record["id"])
    scaled = invoke(helper, requests * 8)
    assert scaled == actual * 8
    print(
        f"Comment regressions: {len(cases)} fixed score/signal cases; {len(scaled)} repeated cases passed."
    )


def summary(output):
    return tuple(
        int(re.search(rf"  {label}: (\d+)", output).group(1))
        for label in ("Scanned", "Approved", "Warning", "Rejected")
    )


def reporting(formatter, root):
    path = root / "source/perimortem/value.hpp"
    path.parent.mkdir(parents=True)
    (root / "TETRO.project").write_text('{"name":"perimortem"}', encoding="utf-8")
    path.write_text(
        "// Tetrodotoxin Project\n// Copyright (c) 2023-present Matt Kaes and contributors\n\n#pragma once\n\nnamespace Perimortem {\n\n// This helper class provides robust state-handling.\nclass Value {};\n\n}\n",
        encoding="utf-8",
    )
    command = [str(formatter), str(path)]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "comment quality Reject" in result.stderr
    assert "Comment quality:" in result.stdout and "Violations:" in result.stdout
    assert result.stdout.index("Comment quality:") < result.stdout.index("Elapsed:")
    checked = subprocess.run(
        [str(formatter), "--check", str(path)], capture_output=True, text=True
    )
    assert checked.returncode == 1 and not checked.stderr, (
        checked.stdout + checked.stderr
    )
    assert summary(result.stdout) == summary(checked.stdout)
    skipped = subprocess.run(
        [str(formatter), "--no_comment_checks", str(path)],
        capture_output=True,
        text=True,
    )
    assert skipped.returncode == 0 and "Comment quality:" not in skipped.stdout, (
        skipped.stdout + skipped.stderr
    )

    for wording, status in (("admits its level", 1), ("accepts its level", 0)):
        path.write_text(
            "// Tetrodotoxin Project\n"
            "// Copyright (c) 2023-present Matt Kaes and contributors\n"
            "\n#pragma once\n\nnamespace Perimortem {\n\n"
            f"// Value builds a diagnostic when the current thread {wording}.\n"
            "// The sink receives its text before the caller can release the source.\n"
            "class Value {};\n}\n",
            encoding="utf-8",
        )
        terminology = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
        assert terminology.returncode == status, terminology.stdout + terminology.stderr
        advice = "replace 'admit' wording with what the code accepts and under which conditions"
        assert (advice in terminology.stderr) == (status == 1), terminology.stderr


def scale(formatter, root):
    folder = root / "source/scale/core"
    folder.mkdir(parents=True)
    (root / "TETRO.project").write_text('{"name":"scale"}', encoding="utf-8")
    header = "// Tetrodotoxin Project\n// Copyright (c) 2023-present Matt Kaes and contributors\n\n"
    count = 64
    for index in range(count):
        text = header + "".join(
            f"// This helper function provides robust state-handling.\nstatic_assert(true);\n\n"
            for _ in range(48)
        )
        (folder / f"unit_{index}.cpp").write_text(text, encoding="utf-8")
    observations = []
    for jobs in (1, 4, 8):
        result = subprocess.run(
            [str(formatter), "--check", "--jobs", str(jobs), str(folder)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        assert result.returncode == 1 and not result.stderr, (
            result.stdout + result.stderr
        )
        statistics = summary(result.stdout)
        assert statistics == (count * 49, count, 0, count * 48), result.stdout
        observations.append(statistics)
    assert observations == [observations[0]] * len(observations)
    print(
        f"Comment scale: {count} files, {count * 49} reviews, matching 1/4/8-worker summaries."
    )


def view_lifetime(formatter, root):
    path = root / "source/perimortem/operation.cpp"
    path.parent.mkdir(parents=True)
    (root / "TETRO.project").write_text('{"name":"perimortem"}', encoding="utf-8")
    license = (
        "// Tetrodotoxin Project\n"
        "// Copyright (c) 2023-present Matt Kaes and contributors\n\n"
    )
    cases = (
        ("The caller keeps the View storage valid until construction returns.", True),
        ("The caller keeps the input View alive for the duration of the call.", True),
        ("The input View must remain valid for the entire call.", True),
        ("The View must remain valid until the callback returns.", False),
        ("The input View must remain valid for the entire call. Its bytes are copied into the result.", False),
        ("Directory reuses one child Path for siblings. A callback that keeps its View must copy the child before returning.", False),
    )
    for comment, warned in cases:
        path.write_text(license + f"// {comment}\nstatic_assert(true);\n", encoding="utf-8")
        result = subprocess.run([str(formatter), str(path)], capture_output=True, text=True)
        found = "instead of restating the View contract" in result.stderr
        assert found == warned, (comment, result.stdout, result.stderr)

    path.write_text(
        license
        + "// The input View must remain valid for the entire call.\n"
        + "struct View {};\n",
        encoding="utf-8",
    )
    result = subprocess.run([str(formatter), str(path)], capture_output=True, text=True)
    assert "instead of restating the View contract" not in result.stderr, result.stderr


def reasoning_examples(helper):
    comments = (
        "Time uses the host's monotonic clock to order local events and measure elapsed time. "
        "Use samples within the current run. Store elapsed durations when timing data needs to "
        "survive a restart, since a duration doesn't depend on the clock's origin.",
        "The caller must guarantee the lifetime of the value.",
        "The sequence always contains exactly 42 values.",
        "The sequence contains values.",
    )
    clock, generic, numbered, plain = invoke(helper, [{"comment": text} for text in comments])
    assert clock["score"] < generic["score"], (clock, generic)
    def signals(row):
        return {signal["name"] for signal in row["signals"]}
    assert "causal account" in signals(clock)
    assert "lifetime relation" in signals(generic)
    # The score recognizes a number as checkable. The reviewer establishes its truth.
    assert "checkable detail" in signals(numbered) - signals(plain)


if __name__ == "__main__":
    formatter, helper, patterns = map(lambda path: Path(path).resolve(), sys.argv[1:])
    subprocess.run([str(patterns)], check=True, timeout=30)
    with tempfile.TemporaryDirectory(prefix="native-comments-") as temporary:
        root = Path(temporary)
        regressions(helper)
        reasoning_examples(helper)
        reporting(formatter, root / "report")
        scale(formatter, root / "scale")
        view_lifetime(formatter, root / "view-lifetime")
