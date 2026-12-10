# Copyright (c) 2023-present Matt Kaes and contributors

"""Check workspace selection and the formatter's independent output modes."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

NOTICE = "// Tetrodotoxin Project\n// Copyright (c) 2023-present Matt Kaes and contributors\n\n"


def write(root, relative, source):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(NOTICE + source, encoding="utf-8")
    return path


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
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert result.returncode == expected, result.stdout + result.stderr
    return result


def modes(formatter, style, root):
    source = write(root, "source/sample/core/mode.cpp", "auto use()->void{}\n")
    before = source.read_bytes()
    result = invoke(formatter, style, root, "--dry-run", str(source), expected=1)
    assert "formatting differs" in result.stderr and source.read_bytes() == before
    quiet = invoke(
        formatter, style, root, "--check", "--dry-run", str(source), expected=1
    )
    assert not quiet.stderr and source.read_bytes() == before
    applied = invoke(formatter, style, root, "--check", str(source))
    assert not applied.stderr and source.read_bytes() != before
    assert "1 formatted" in applied.stdout and "Violations: 0" in applied.stdout
    formatted = source.read_bytes()
    stable = invoke(formatter, style, root, "--check", str(source))
    assert not stable.stderr and "0 formatted" in stable.stdout
    assert source.read_bytes() == formatted

    bad = write(root, "source/sample/core/rejected.cpp", "#if 0\nfriend\n#endif\n")
    before = bad.read_bytes()
    rejected = invoke(formatter, style, root, "--check", str(bad), expected=1)
    assert not rejected.stderr and "Violations: 1" in rejected.stdout
    assert bad.read_bytes() != before
    malformed = write(
        root, "source/sample/core/malformed.cpp", "auto broken( -> void {\n"
    )
    before = malformed.read_bytes()
    rejected = invoke(formatter, style, root, "--check", str(malformed), expected=1)
    assert not rejected.stderr and "Violations:" in rejected.stdout, rejected.stderr
    assert malformed.read_bytes() == before
    visible = invoke(formatter, style, root, str(malformed), expected=1)
    assert "error:" in visible.stderr and "source analysis failed" in visible.stderr

    parallel = root / "parallel"
    invalid = []
    valid = []
    for index in range(8):
        invalid.append(
            write(parallel, f"invalid_{index}.cpp", "auto broken( -> void {\n")
        )
        valid.append(
            write(parallel, f"valid_{index}.cpp", f"auto use_{index}()->void{{}}\n")
        )
    originals = {path: path.read_bytes() for path in invalid + valid}
    checked = invoke(
        formatter, style, root, "--check", "--jobs", "8", str(parallel), expected=1
    )
    assert not checked.stderr and "Violations: 8" in checked.stdout, (
        checked.stdout + checked.stderr
    )
    assert all(path.read_bytes() == originals[path] for path in invalid)
    assert all(path.read_bytes() != originals[path] for path in valid)


def discovery(formatter, style, root):
    selected = []
    for name in ("source", "validation", "examples", "tests", "benchmarks"):
        selected.append(
            write(root, f"{name}/selected.cpp", f"auto use_{name}()->void{{}}\n")
        )
    selected.append(write(root, "tests/native.c", "void native(void){}\n"))
    selected.append(
        write(
            root,
            "source/sample/core/point.hpp",
            "#pragma once\nnamespace Sample::Core { struct Point {}; }\n",
        )
    )
    ignored = [
        write(root, "source/.generated/hidden.cpp", "auto hidden()->void{}\n"),
        write(root, "source/bazel-cache/cached.cpp", "auto cached()->void{}\n"),
        write(root, "vendor/foreign.cpp", "auto foreign()->void{}\n"),
        write(root, "root.cpp", "auto other()->void{}\n"),
    ]
    original = {path: path.read_bytes() for path in selected + ignored}
    default = invoke(formatter, style, root)
    assert "7 files" in default.stdout and "Violations: 0" in default.stdout
    assert all(path.read_bytes() != original[path] for path in selected)
    assert all(path.read_bytes() == original[path] for path in ignored)
    explicit = invoke(formatter, style, root, "--all", "--check")
    assert not explicit.stderr and "7 files, 0 formatted" in explicit.stdout
    assert all(path.read_bytes() == original[path] for path in ignored)

    selected[0].write_bytes(original[selected[0]])
    conflict = invoke(formatter, style, root, "--all", str(selected[0]), expected=2)
    assert "omit explicit paths" in conflict.stderr
    assert selected[0].read_bytes() == original[selected[0]]
    invoke(formatter, style, root, str(selected[0]), str(selected[0]))


def fixtures(formatter, style, root):
    authored = [
        write(root, relative, f"auto use_{index}()->void{{}}\n")
        for index, relative in enumerate(
            (
                "source/sample/data/value.cpp",
                "validation/tests/value.cpp",
                "validation/integration/helper.cpp",
                "validation/database/value.cpp",
            )
        )
    ]
    inputs = [
        write(root, "validation/data/explicit.cpp", "auto input()->void{}\n"),
        write(root, "validation/data/format/before.cpp", "auto before()->void{}\n"),
        write(root, "validation/data/nested/broken.hpp", "auto broken( -> void {\n"),
    ]
    inputs[-1].write_bytes(b"\xff\x00auto broken( -> void {\r\n")
    originals = {path: path.read_bytes() for path in authored + inputs}
    selections = [((), 4), (("--all",), 4), (("validation",), 3), ((".",), 4)]
    if os.name == "nt":
        selections.append((("VALIDATION",), 3))
    for arguments, count in selections:
        for path in authored:
            path.write_bytes(originals[path])
        result = invoke(formatter, style, root, *arguments)
        assert f"{count} files" in result.stdout, result.stdout + result.stderr
        assert all(path.read_bytes() == originals[path] for path in inputs)
        assert all(path.read_bytes() != originals[path] for path in authored[1:])

    invoke(formatter, style, root, str(inputs[0]))
    assert inputs[0].read_bytes() != originals[inputs[0]]
    assert all(path.read_bytes() == originals[path] for path in inputs[1:])
    invoke(formatter, style, root, "validation/data/format")
    assert inputs[1].read_bytes() != originals[inputs[1]]
    assert inputs[-1].read_bytes() == originals[inputs[-1]]


def workspace(formatter, style, root):
    project = root / "workspace"
    source = write(
        project,
        "source/sample/core/configured.cpp",
        "#ifndef SELECTED\n#error Missing compiler arguments\n#endif\nstatic_assert(SELECTED == 17);\n",
    )
    caller = root / "caller"
    caller.mkdir()
    decoy = write(caller, "source/untouched.cpp", "auto untouched()->void{}\n")
    before = decoy.read_bytes()
    result = invoke(
        formatter,
        style,
        caller,
        "--check",
        "source/sample/core/configured.cpp",
        "--",
        "-DSELECTED=17",
        workspace=project,
    )
    assert not result.stderr and "1 files" in result.stdout
    assert decoy.read_bytes() == before
    discovered = invoke(
        formatter, style, caller, "--all", "--", "-DSELECTED=17", workspace=project
    )
    assert "1 files" in discovered.stdout and decoy.read_bytes() == before


def arguments(formatter, style, root):
    empty = root / "empty"
    empty.mkdir()
    result = invoke(formatter, style, empty, expected=2)
    assert "No .c, .h, .cpp or .hpp files" in result.stderr
    for argument in ("--style", "--compile-commands", "--jobs", "--header-budget-ms"):
        missing = invoke(formatter, style, root, argument, expected=2)
        assert "requires a value" in missing.stderr
    for argument in ("--jobs", "--header-budget-ms"):
        for value in ("0", "-1", "2junk", "4294967296"):
            rejected = invoke(formatter, style, root, argument, value, expected=2)
            assert "positive integer" in rejected.stderr
    unknown = invoke(formatter, style, root, "--unknown", expected=2)
    assert "Unknown option" in unknown.stderr
    for help_argument in ("--help", "-h"):
        help_result = invoke(formatter, style, empty, help_argument)
        assert "--all" in help_result.stdout and "--dry-run" in help_result.stdout


if __name__ == "__main__":
    formatter = Path(sys.argv[1]).resolve()
    style = Path("source/bazel/rules/.clang-format").resolve()
    with tempfile.TemporaryDirectory(prefix="native-cli-") as temporary:
        root = Path(temporary)
        for name in ("modes", "discovery", "fixtures", "workspace", "arguments"):
            (root / name).mkdir()
        modes(formatter, style, root / "modes")
        discovery(formatter, style, root / "discovery")
        fixtures(formatter, style, root / "fixtures")
        workspace(formatter, style, root / "workspace")
        arguments(formatter, style, root / "arguments")
    print(
        "Native CLI discovery, quiet writes, read-only previews and argument checks passed."
    )
