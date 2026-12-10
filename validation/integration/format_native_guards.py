# Copyright (c) 2023-present Matt Kaes and contributors

"""Check numeric fallbacks, resolved comparisons and repository type ownership."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

NOTICE = "// Tetrodotoxin Project\n// Copyright (c) 2023-present Matt Kaes and contributors\n\n"


def project(root, name="sample"):
    root.mkdir()
    (root / "TETRO.project").write_text(
        json.dumps({"name": name, "dependencies": {}}), encoding="utf-8"
    )


def write(root, relative, source):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(NOTICE + source, encoding="utf-8", newline="\n")
    return path


def invoke(formatter, style, root, *arguments, expected=0):
    environment = dict(os.environ)
    environment.pop("BUILD_WORKSPACE_DIRECTORY", None)
    result = subprocess.run(
        [
            str(formatter),
            "--style",
            str(style),
            "--no_comment_checks",
            *map(str, arguments),
        ],
        cwd=root,
        env=environment,
        capture_output=True,
        encoding="utf-8",
        timeout=30,
    )
    assert result.returncode == expected, result.stdout + result.stderr
    assert "source analysis failed" not in result.stderr, result.stdout + result.stderr
    return result


def numeric(formatter, style, root):
    missing = write(
        root,
        "source/sample/core/missing.cpp",
        "auto count(int value) -> int { return value; }\n",
    )
    before = missing.read_bytes()
    result = invoke(formatter, style, root, "--dry-run", missing, expected=1)
    assert "requires S32" in result.stderr and "unavailable" in result.stderr
    assert missing.read_bytes() == before

    for name, aliases, spelling in (
        ("available", "using S32 = int;\n", "S32"),
        ("wide", "using S32 = int; using S64 = long long;\n", "S64"),
    ):
        source = "long" if name == "wide" else "int"
        path = write(
            root,
            f"source/sample/core/{name}.cpp",
            aliases + f"auto count({source} value) -> {source} {{ return value; }}\n",
        )
        invoke(formatter, style, root, path)
        assert f"auto count({spelling} value) -> {spelling}" in path.read_text(
            encoding="utf-8"
        )
        invoke(formatter, style, root, "--dry-run", path)

    cases = (
        (
            "width",
            "using S32 = long long; auto count(int value) -> int { return value; }\n",
            "wrong width",
        ),
        (
            "shadow",
            "using S32 = int; auto count() -> int { using S32 = char; return 1; }\n",
            "shadowed",
        ),
        (
            "size",
            "using size_t = unsigned long long; auto count(size_t value) -> size_t { return value; }\n",
            "value contract",
        ),
        (
            "real",
            "auto count(long double value) -> long double { return value; }\n",
            "value contract",
        ),
    )
    for name, source, message in cases:
        path = write(root, f"source/sample/core/{name}.cpp", source)
        result = invoke(formatter, style, root, "--dry-run", path, expected=1)
        assert message in result.stderr, result.stderr

    c = write(
        root,
        "source/sample/core/c.c",
        "typedef int S32;\nint count(int value) { return value; }\n",
    )
    invoke(formatter, style, root, c)
    assert "S32 count(S32 value)" in c.read_text(encoding="utf-8")
    invoke(formatter, style, root, "--dry-run", c)

    fusion = write(
        root,
        "source/sample/core/fusion.h",
        '#pragma once\ntypedef int S32;\n#ifdef __cplusplus\nextern "C" {\n#endif\nint count(int value);\n#ifdef __cplusplus\n}\n#endif\n',
    )
    invoke(formatter, style, root, fusion)
    assert "S32 count(S32 value);" in fusion.read_text(encoding="utf-8")
    invoke(formatter, style, root, "--dry-run", fusion, "--", "-xc++", "-std=c++23")


def comparisons(formatter, style, root, database):
    path = write(
        root,
        "source/toolchain/format_native/query.cpp",
        '#include <string_view>\nauto check(std::string_view value, bool ready) -> bool {\nif (value == "a" || value == "b") { return ready; }\nreturn false;\n}\n',
    )
    record = next(
        value
        for value in json.loads((database / "compile_commands.json").read_text())
        if value["file"].endswith("/configuration.cpp")
    )
    original = record["file"]
    record["file"] = str(path)
    record["arguments"] = [
        str(path) if value == original else value for value in record["arguments"]
    ]
    (root / "compile_commands.json").write_text(json.dumps([record]), encoding="utf-8")
    database = root
    result = invoke(formatter, style, root, "--compile-commands", database, path)
    assert "compound if" not in result.stderr
    assert 'value == "a" || value == "b"' in path.read_text(encoding="utf-8")
    invoke(formatter, style, root, "--compile-commands", database, "--dry-run", path)

    path = write(
        root,
        "source/toolchain/format_native/queries.cpp",
        "struct Query { auto size() const -> unsigned; };\nauto check(const Query& query) -> bool { if (query.size() > 0 && query.size() < 4) { return true; } return false; }\n",
    )
    invoke(formatter, style, root, path)
    assert "query.size() > 0 && query.size() < 4" in path.read_text(encoding="utf-8")

    path = write(
        root,
        "source/toolchain/format_native/writable.cpp",
        "struct Flag { auto operator==(Flag&) -> bool; };\nauto global(const Flag&, const Flag&) -> bool;\nauto use(Flag& a, Flag& b, bool ready, bool (*callback)()) -> void {\nif (a == b && ready) {}\nif (global(a, b) && ready) {}\nif (callback() && ready) {}\n}\n",
    )
    result = invoke(formatter, style, root, "--dry-run", path, expected=1)
    assert result.stderr.count("compound if condition uses") == 3, result.stderr


def duplicates(formatter, style, root):
    first = write(root, "source/sample/core/first.cpp", "struct Shared {};\n")
    second = write(root, "source/sample/core/second.cpp", "struct Shared {};\n")
    result = invoke(formatter, style, root, first, second, expected=1)
    assert result.stderr.count("defined in multiple .cpp files") == 2, result.stderr
    for jobs in (1, 4):
        result = invoke(
            formatter, style, root, "--check", "--jobs", jobs, first, expected=1
        )
        assert not result.stderr and "Violations: 1" in result.stdout, (
            result.stdout + result.stderr
        )

    second.write_text(NOTICE + "struct Different {};\n", encoding="utf-8", newline="\n")
    invoke(formatter, style, root, first)

    first.write_text(
        NOTICE
        + "template<class T> struct Shared {};\ntemplate<class T> struct Shared<T*> {};\n",
        encoding="utf-8",
        newline="\n",
    )
    invoke(formatter, style, root, first)
    first.write_text(
        NOTICE + "auto use(class Shared*) -> void {}\n", encoding="utf-8", newline="\n"
    )
    second.write_text(NOTICE + "struct Shared {};\n", encoding="utf-8", newline="\n")
    invoke(formatter, style, root, first)

    first.write_text(
        NOTICE
        + 'auto text = R"(struct Shared {}; { } )";\n#define TEXT "class Shared {}"\n',
        encoding="utf-8",
        newline="\n",
    )
    invoke(formatter, style, root, first)

    header = write(
        root,
        "source/sample/core/shared.hpp",
        "#pragma once\nnamespace Sample::Core { struct Shared {}; }\n",
    )
    first.write_text(NOTICE + '#include "shared.hpp"\n', encoding="utf-8", newline="\n")
    second.write_text(
        NOTICE + '#include "shared.hpp"\n', encoding="utf-8", newline="\n"
    )
    invoke(formatter, style, root, first, second)

    first.write_text(
        NOTICE + "struct alignas(16) FirstAligned {};\n", encoding="utf-8", newline="\n"
    )
    second.write_text(
        NOTICE + "struct alignas(64) SecondAligned {};\n",
        encoding="utf-8",
        newline="\n",
    )
    invoke(formatter, style, root, first, second)


def header_budgets(formatter, helper, style, root):
    project(root, "toolchain")
    approved = (
        "aliases",
        "callbacks",
        "conditions",
        "directives",
        "forbidden",
        "initializers",
        "memory",
        "paragraphs",
        "pch",
        "returns",
        "structure",
        "types",
    )
    paths, expected = [], []
    for name in approved:
        paths.append(
            write(root, f"source/toolchain/format_native/{name}.hpp", "#pragma once\n")
        )
        expected.append((0, 1))

    for relative, budget in (
        ("source/toolchain/format_native/new_rule.hpp", 350),
        ("source/toolchain/format_native/nested/aliases.hpp", 350),
        ("source/toolchain/public/aliases.hpp", 200),
    ):
        paths.append(write(root, relative, "#pragma once\n"))
        expected.append((budget, 1))

    foreign = root / "foreign"
    project(foreign)
    paths.append(
        write(foreign, "source/toolchain/format_native/aliases.hpp", "#pragma once\n")
    )
    expected.append((200, 1))
    result = subprocess.run(
        [str(helper), *map(str, paths)], capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert [
        tuple(map(int, line.split())) for line in result.stdout.splitlines()
    ] == expected

    header = paths[0]
    header.write_text(
        NOTICE + "#pragma once\n#define TOOLCHAIN_PRIVATE_HEADER 1\n"
        "namespace Toolchain::FormatNative { struct Aliases {\n"
        + "".join(f"int field_{index};\n" for index in range(6000))
        + "}; }\n",
        encoding="utf-8",
    )
    result = invoke(
        formatter,
        style,
        root,
        "--dry-run",
        "--header-budget-ms",
        "1",
        header,
        expected=1,
    )
    assert "header parsing took" in result.stderr, result.stderr

    header.write_text(
        NOTICE + "#pragma once\n#define TOOLCHAIN_PRIVATE_HEADER 1\n"
        "namespace Toolchain::FormatNative { struct Aliases { friend class Peer; }; }\n",
        encoding="utf-8",
    )
    result = invoke(formatter, style, root, "--dry-run", header, expected=1)
    assert "friend declaration is forbidden" in result.stderr, result.stderr
    print(
        "LLVM timing exceptions require reviewed repository paths; explicit limits and other guards remain active."
    )


if __name__ == "__main__":
    formatter = Path(sys.argv[1]).resolve()
    ownership = Path(sys.argv[2]).resolve()
    style = Path("source/bazel/rules/.clang-format").resolve()
    database = Path(".bin/bin/_format_commands").resolve()
    with tempfile.TemporaryDirectory(prefix="native-guards-") as temporary:
        root = Path(temporary)
        project(root / "numeric")
        project(root / "comparisons", "toolchain")
        project(root / "duplicates")
        numeric(formatter, style, root / "numeric")
        comparisons(formatter, style, root / "comparisons", database)
        duplicates(formatter, style, root / "duplicates")
        header_budgets(formatter, ownership, style, root / "budgets")
    print(
        "Numeric fallbacks, C interfaces, const comparisons and cross-file type guards passed."
    )
