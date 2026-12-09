# Copyright (c) 2023-present Matt Kaes and contributors

"""Check descriptor include order and configuration export in temporary projects."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

BEGIN = "# SDK dependency include buckets begin."
END = "# SDK dependency include buckets end."
NOTICE = "// Tetrodotoxin Project\n// Copyright (c) 2023-present Matt Kaes and contributors\n\n"


def invoke(formatter, style, root, *arguments, expected=0, workspace=None):
    environment = dict(os.environ)
    environment.pop("BUILD_WORKSPACE_DIRECTORY", None)
    if workspace is not None:
        environment["BUILD_WORKSPACE_DIRECTORY"] = str(workspace)
    result = subprocess.run(
        [str(formatter), "--style", str(style), "--no_comment_checks", *arguments],
        cwd=root,
        env=environment,
        capture_output=True,
        encoding="utf-8",
        timeout=30,
    )
    assert result.returncode == expected, result.stdout + result.stderr
    return result


def descriptor(root, name="sample", dependencies=None):
    value = {
        "name": name,
        "version": "1.0.0",
        "dependencies": dependencies if dependencies is not None else {},
    }
    (root / "TETRO.project").write_text(json.dumps(value), encoding="utf-8")


def expected_style(base, projects):
    categories = [
        BEGIN,
        "IncludeCategories:",
        "  - Regex:      '^<.*\\.h>'",
        "    Priority:   1",
    ]
    for priority, project in enumerate(projects, 2):
        categories.extend(
            [
                f"  - Regex:      '^\"{re.escape(project)}/'",
                f"    Priority:   {priority}",
            ]
        )
    categories.extend(
        [
            "  - Regex:      '^\".*\"'",
            f"    Priority:   {len(projects) + 2}",
            "  - Regex:      '.*'",
            f"    Priority:   {len(projects) + 3}",
            END,
        ]
    )
    return (
        base[: base.index(BEGIN)]
        + "\n".join(categories)
        + base[base.index(END) + len(END) :]
    )


def exports(formatter, style, root):
    projects = ["toolchain", "zebra_sdk", "perimortem", "alpha_sdk"]
    descriptor(
        root,
        "Sample.Core",
        {
            "github.com": {
                "last-owner": {"Zebra-SDK": "1", "Perimortem": "2", "Sample.Core": "3"},
                "first-owner": {"Alpha.SDK": "4", "perimortem": "5"},
            },
            "another-host": {"owner": {"Zebra-SDK": "6"}},
        },
    )
    output = root / ".vscode" / ".clang-format"
    result = invoke(
        formatter, style, root, "--export-configuration", ".vscode/.clang-format"
    )
    assert "Generated format configuration" in result.stdout
    expected = expected_style(style.read_text(encoding="utf-8"), projects).encode(
        "utf-8"
    )
    assert output.read_bytes() == expected
    invoke(formatter, style, root, "--export-configuration", str(output))
    assert output.read_bytes() == expected

    for name in ("toolchain", "tetro_toolchain"):
        descriptor(root, name)
        invoke(formatter, style, root, "--export-configuration", "empty.clang-format")
        assert (root / "empty.clang-format").read_bytes() == expected_style(
            style.read_text(encoding="utf-8"), []
        ).encode("utf-8")

    descriptor(root)
    local_style = root / "config" / "base.clang-format"
    local_style.parent.mkdir()
    local_style.write_bytes(
        style.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    )
    caller = root / "caller"
    caller.mkdir()
    invoke(
        formatter,
        "config/base.clang-format",
        caller,
        "--export-configuration",
        "from-bazel.clang-format",
        workspace=root,
    )
    assert (root / "from-bazel.clang-format").read_bytes() == expected_style(
        style.read_text(encoding="utf-8"), ["toolchain"]
    ).encode("utf-8")
    assert not (caller / "from-bazel.clang-format").exists()


def includes(formatter, style, root):
    descriptor(root, "sample", {"github.com": {"owner": {"zebra": "1", "alpha": "2"}}})
    ordered = [
        '"sample/core/sorted.hpp"',
        "<first.h>",
        "<last.h>",
        '"toolchain/toolchain.hpp"',
        '"zebra/core/item.hpp"',
        '"alpha/core/item.hpp"',
        '"sample/core/item.hpp"',
    ]
    headers = root / "headers"
    for include in ordered:
        path = headers / include[1:-1]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#pragma once\n", encoding="utf-8")
    source = root / "source" / "sample" / "core" / "sorted.cpp"
    source.parent.mkdir(parents=True)
    source.write_text(
        NOTICE + "\n".join("#include " + item for item in reversed(ordered)) + "\n",
        encoding="utf-8",
    )
    before = source.read_bytes()
    preview = invoke(
        formatter,
        style,
        root,
        "--dry-run",
        str(source),
        "--",
        "-I" + str(headers),
        expected=1,
    )
    assert "formatting differs" in preview.stderr and source.read_bytes() == before
    invoke(formatter, style, root, str(source), "--", "-I" + str(headers))
    actual = [
        line.removeprefix("#include ")
        for line in source.read_text(encoding="utf-8").splitlines()
        if line.startswith("#include ")
    ]
    assert actual == ordered, actual
    stable = source.read_bytes()
    invoke(formatter, style, root, str(source), "--", "-I" + str(headers))
    assert source.read_bytes() == stable


def failures(formatter, style, root):
    descriptor(root)
    output = root / "output.clang-format"
    output.write_text("preserved", encoding="utf-8")
    for arguments in (
        ("--all",),
        ("--check",),
        ("--dry-run",),
        ("file.cpp",),
        ("--compile-commands", "missing"),
        ("--", "-DVALUE=1"),
    ):
        rejected = invoke(
            formatter,
            style,
            root,
            "--export-configuration",
            str(output),
            *arguments,
            expected=2,
        )
        assert "selects one generated output" in rejected.stderr
        assert output.read_text(encoding="utf-8") == "preserved"
    invoke(formatter, style, root, "--export-configuration", expected=2)
    for destination in (
        "../escaped.clang-format",
        str(root.parent / "escaped.clang-format"),
    ):
        rejected = invoke(
            formatter, style, root, "--export-configuration", destination, expected=2
        )
        assert "leaves the workspace" in rejected.stderr
        assert not (root.parent / "escaped.clang-format").exists()

    if os.name == "nt":
        outside = root.parent / "outside"
        outside.mkdir()
        junction = root / "junction"
        linked = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(junction), str(outside)],
            capture_output=True,
        )
        assert linked.returncode == 0, linked.stdout + linked.stderr
        rejected = invoke(
            formatter,
            style,
            root,
            "--export-configuration",
            "junction/escaped.clang-format",
            expected=2,
        )
        assert (
            "leaves the workspace" in rejected.stderr
            and not (outside / "escaped.clang-format").exists()
        )

    marker = root / "toolchain.json"
    marker.write_text("{}", encoding="utf-8")
    rejected = invoke(
        formatter, style, root, "--export-configuration", str(output), expected=2
    )
    assert "Remove toolchain.json" in rejected.stderr
    marker.unlink()

    for value in (
        "not json",
        "{name: sample, dependencies: {}}",
        "[]",
        '{"name":12,"dependencies":{}}',
        '{"name":"sample"}',
        '{"name":"sample","dependencies":[]}',
        '{"name":"sample","dependencies":{"host":[]}}',
        '{"name":"sample","dependencies":{"host":{"owner":[]}}}',
    ):
        (root / "TETRO.project").write_text(value, encoding="utf-8")
        rejected = invoke(
            formatter, style, root, "--export-configuration", str(output), expected=2
        )
        assert "TETRO.project" in rejected.stderr
        assert output.read_text(encoding="utf-8") == "preserved"
    (root / "TETRO.project").unlink()
    rejected = invoke(
        formatter, style, root, "--export-configuration", str(output), expected=2
    )
    assert "requires TETRO.project" in rejected.stderr
    descriptor(root)
    no_markers = root / "unmarked.clang-format"
    no_markers.write_text("BasedOnStyle: Chromium\n", encoding="utf-8")
    rejected = invoke(
        formatter, no_markers, root, "--export-configuration", str(output), expected=2
    )
    assert "include markers" in rejected.stderr
    assert output.read_text(encoding="utf-8") == "preserved"


if __name__ == "__main__":
    formatter = Path(sys.argv[1]).resolve()
    style = Path("source/bazel/rules/.clang-format").resolve()
    with tempfile.TemporaryDirectory(prefix="native-configuration-") as temporary:
        root = Path(temporary)
        for name, check in (
            ("exports", exports),
            ("includes", includes),
            ("failures", failures),
        ):
            (root / name).mkdir()
            check(formatter, style, root / name)
    print(
        "Native descriptor include order, stable formatting and configuration export passed."
    )
