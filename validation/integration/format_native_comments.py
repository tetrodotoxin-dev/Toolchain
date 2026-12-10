# Copyright (c) 2023-present Matt Kaes and contributors

"""Compare native comment review with the reviewed corpus and larger inputs."""

from collections import Counter
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def model():
    path = Path("source/bazel/rules/comment_quality.py")
    spec = importlib.util.spec_from_file_location("comment_quality", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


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
    wanted = Counter((signal.name, signal.points) for signal in expected.signals)
    observed = Counter(
        (signal["name"], signal["points"]) for signal in actual["signals"]
    )
    assert (expected.score, expected.decision, wanted) == (
        actual["score"],
        actual["decision"],
        observed,
    ), (
        name,
        expected,
        actual,
    )


def corpus(helper, classifier, root):
    rows = [
        json.loads(line)
        for line in Path("validation/data/comment_quality/corpus.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    originals = {row["id"]: row for row in rows if "comment" in row or "source" in row}
    requests, expected, names = [], [], []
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

        if "source" in row:
            path = root / row["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(row["source"], encoding="utf-8")
            context = classifier.source_slice(path, row["line"])
            requests.append(
                {
                    "comment": context.comment,
                    "attached": context.attached,
                    "path": row["path"],
                    "code": row["source"],
                }
            )
            expected.append(classifier.classify_file(path, row["line"]))
        else:
            requests.append({"comment": row["comment"]})
            expected.append(classifier.classify(row["comment"]))
        names.append(entry["id"])
        if "attached" in row:
            context = classifier.SourceSlice(
                row.get("path", "source/perimortem/memory/dynamic/vector.hpp"),
                1,
                row["comment"],
                row.get("attached_line", 1),
                row["attached"],
            )
            requests.append(
                {
                    "comment": context.comment,
                    "attached": context.attached,
                    "path": context.path,
                }
            )
            expected.append(
                classifier.source_verdict(
                    classifier.classify(context.comment),
                    context,
                    classifier.source_signals(context),
                )
            )
            names.append(entry["id"] + "/context")

    actual = invoke(helper, requests)
    for name, wanted, observed in zip(names, expected, actual):
        compare(wanted, observed, name)
    assert len(rows) == 180
    scaled = invoke(helper, requests * 8)
    assert scaled == actual * 8
    print(
        f"Comment corpus: {len(rows)} entries, {len(requests)} score/signal comparisons; {len(scaled)} repeated comparisons passed."
    )


def extraction(helper, classifier):
    sys.path.insert(0, str(Path("source/bazel/rules").resolve()))
    from source_policy import SourceAnalysis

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
    requests, expected = [], []
    for source in sources:
        analysis = SourceAnalysis(source)
        path = "source/perimortem/value.hpp"
        requests.append({"source": source, "path": path})
        expected.append(
            classifier.classify_comments(path, source, analysis.comments, analysis.code)
        )
    for index, (wanted, observed) in enumerate(zip(expected, invoke(helper, requests))):
        assert len(wanted) == len(observed), (index, wanted, observed)
        for before, after in zip(wanted, observed):
            compare(before, after, f"extraction/{index}")
            assert before.line == after["line"], (index, before, after)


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


if __name__ == "__main__":
    formatter, helper, patterns = map(lambda path: Path(path).resolve(), sys.argv[1:])
    subprocess.run([str(patterns)], check=True, timeout=30)
    with tempfile.TemporaryDirectory(prefix="native-comments-") as temporary:
        root = Path(temporary)
        classifier = model()
        corpus(helper, classifier, root / "corpus")
        extraction(helper, classifier)
        reporting(formatter, root / "report")
        scale(formatter, root / "scale")
