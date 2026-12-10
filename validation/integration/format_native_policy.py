# Copyright (c) 2023-present Matt Kaes and contributors

"""Exercise source policies independently of the host's selected branches."""

from pathlib import Path
import re
import subprocess
import sys
import tempfile

NOTICE = "// Tetrodotoxin Project\n// Copyright (c) 2023-present Matt Kaes and contributors\n\n"


def inspect(formatter, root, relative, source, message=None):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(NOTICE + source, encoding="utf-8")
    command = [str(formatter), "--no_comment_checks", str(path)]
    if path.suffix == ".h":
        command.extend(["--", "-std=c++23", "-xc++"])
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    assert "source analysis failed" not in result.stderr, result.stdout + result.stderr
    expected = 0 if message is None else 1
    assert result.returncode == expected, (relative, result.stdout, result.stderr)
    if message:
        assert message in result.stderr, result.stdout + result.stderr
    formatted = path.read_bytes()
    repeated = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    assert repeated.returncode == expected, repeated.stdout + repeated.stderr
    assert path.read_bytes() == formatted
    before = [line.split(": ", 1)[-1] for line in result.stderr.splitlines()]
    after = [line.split(": ", 1)[-1] for line in repeated.stderr.splitlines()]
    assert after == before, (result.stderr, repeated.stderr)
    return result.stderr


def safety(formatter, root):
    examples = [
        ("struct Secret { friend class Peer; };", "friend declaration"),
        ("struct Hidden;", "forward declarations are forbidden"),
        ("enum class Hidden : char;", "forward declarations are forbidden"),
        ("wchar_t value;", "wchar_t and its aliases"),
        ("WCHAR value;", "wchar_t and its aliases"),
        ('auto text = L"wide";', "wide literals are forbidden"),
        ("auto value = L'x';", "wide literals are forbidden"),
        ("struct State { mutable char value; };", "mutable is forbidden"),
        ("__builtin_unreachable();", "__builtin_unreachable is forbidden"),
        ("std::unreachable();", "__builtin_unreachable is forbidden"),
        ("__assume(0);", "__builtin_unreachable is forbidden"),
        ("__assume(false);", "__builtin_unreachable is forbidden"),
        ("static_cast<char*>(value);", "named casts use"),
        ("reinterpret_cast<char*>(value);", "named casts use"),
        ("const_cast<char*>(value);", "named casts use"),
        ("dynamic_cast<Value*>(value);", "named casts use"),
        ("std::bit_cast<unsigned>(value);", "named casts use"),
        ("__builtin_bit_cast(unsigned, value);", "named casts use"),
    ]
    for index, (source, message) in enumerate(examples):
        inspect(
            formatter,
            root,
            f"source/sample/core/inactive_{index}.cpp",
            "#if 0\n" + source + "\n#endif\n",
            message,
        )

    macro = inspect(
        formatter,
        root,
        "source/sample/core/macro.cpp",
        "#define SECRET friend\n#define CONVERT static_cast\n",
        "friend declaration",
    )
    assert "named casts use" in macro
    active = inspect(
        formatter,
        root,
        "source/sample/core/active.cpp",
        "struct Secret { friend class Peer; };\n",
        "friend declaration",
    )
    assert active.count("friend declaration") == 1, active
    inspect(
        formatter,
        root,
        "source/sample/core/convert.cpp",
        "auto convert(void* value) -> char* { return static_cast<char*>(value); }\n",
        "named casts use",
    )
    inspect(
        formatter,
        root,
        "source/perimortem/core/data.h",
        "#ifdef __cplusplus\nauto convert(void* value) -> char* { return static_cast<char*>(value); }\n#endif\n",
        "named casts use",
    )
    inspect(
        formatter,
        root,
        "source/sample/core/literals.cpp",
        "// friend wchar_t mutable static_cast __builtin_unreachable\n"
        '#define TEXT "friend WCHAR UINT32_MAX"\n'
        'auto text = R"tag(\n#include <stdint.h>\nfriend L"wide"\n)tag";\n'
        'auto unicode = u"UTF-16";\n',
    )
    for index, name in enumerate(
        (
            "INT8_MIN",
            "UINT32_MAX",
            "INT_LEAST64_MAX",
            "INT_FAST16_MIN",
            "INTMAX_MAX",
            "SIZE_MAX",
            "UINT64_C",
        )
    ):
        inspect(
            formatter,
            root,
            f"source/sample/core/limit_{index}.cpp",
            f"#define {name} 7\n",
            "standard integer macros",
        )
    inspect(
        formatter,
        root,
        "source/sample/core/ordinary.cpp",
        "#define MAXIMUM 7\n#define INT33_MAX 7\n#define INT32_COUNT 7\n",
    )
    for index, name in enumerate(("stdint.h", "inttypes.h", "cstdint", "cinttypes")):
        inspect(
            formatter,
            root,
            f"source/sample/core/include_{index}.cpp",
            f"#if 0\n#include <{name}>\n#endif\n",
            "canonical integer vocabulary",
        )


def boundaries(formatter, root):
    project = root / "toolchain"
    project.mkdir()
    (project / "TETRO.project").write_text('{"name":"toolchain"}', encoding="utf-8")
    prefix = "source/toolchain/format_native/"

    def check(relative, source, accepted, name="toolchain"):
        inspect(
            formatter,
            project,
            relative,
            source,
            None if accepted else "named casts use",
        )

    narrow = "auto narrow(unsigned long long value) -> unsigned { return static_cast<unsigned>(value); }\n"
    pointer = (
        "#define PCRE2_SPTR const unsigned char*\n"
        "auto bytes(const char* value) -> PCRE2_SPTR { return reinterpret_cast<PCRE2_SPTR>(value); }\n"
    )
    check(prefix + "layout.cpp", narrow, True)
    check(prefix + "directives.cpp", narrow, True)
    check(prefix + "comments/pattern.cpp", pointer, True)
    check(
        prefix + "layout.cpp", "#if 0\nstatic_cast < unsigned >(value);\n#endif\n", True
    )
    for relative, conversion in (
        ("layout.cpp", "static_cast<int>(value)"),
        ("layout.cpp", "reinterpret_cast<PCRE2_SPTR>(value)"),
        ("layout.cpp", "const_cast<unsigned>(value)"),
        ("directives.cpp", "static_cast<unsigned long>(value)"),
        ("directives.cpp", "reinterpret_cast<PCRE2_SPTR>(value)"),
        ("comments/pattern.cpp", "static_cast<unsigned>(value)"),
        ("comments/pattern.cpp", "dynamic_cast<Value*>(value)"),
        ("layout.cpp", "std::bit_cast<unsigned>(value)"),
        ("comments/pattern.cpp", "__builtin_bit_cast(unsigned, value)"),
        ("nested/layout.cpp", "static_cast<unsigned>(value)"),
        ("unreviewed.cpp", "reinterpret_cast<PCRE2_SPTR>(value)"),
    ):
        check(prefix + relative, "#if 0\n" + conversion + ";\n#endif\n", False)
    check(
        prefix + "layout.hpp",
        "#pragma once\n#define TOOLCHAIN_PRIVATE_HEADER 1\n#if 0\nstatic_cast<unsigned>(value);\n#endif\n",
        False,
    )
    inspect(
        formatter,
        project,
        prefix + "layout.cpp",
        "#if 0\nfriend\n#endif\n",
        "friend declaration",
    )

    (project / "TETRO.project").write_text('{"name":"other"}', encoding="utf-8")
    for relative, conversion in (
        ("layout.cpp", "static_cast<unsigned>(value)"),
        ("comments/pattern.cpp", "reinterpret_cast<PCRE2_SPTR>(value)"),
    ):
        check(prefix + relative, "#if 0\n" + conversion + ";\n#endif\n", False, "other")

    header = project / prefix / "limit.hpp"
    heavy = header.with_name("heavy.hpp")
    heavy.write_text(
        "struct Heavy {\n"
        + "".join(f"int field_{index};\n" for index in range(6000))
        + "};\n",
        encoding="utf-8",
    )
    header.write_text(
        NOTICE
        + '#pragma once\n#define TOOLCHAIN_PRIVATE_HEADER 1\n#include "heavy.hpp"\n',
        encoding="utf-8",
    )
    for name in ("toolchain", "other"):
        (project / "TETRO.project").write_text(
            '{"name":"' + name + '"}', encoding="utf-8"
        )
        result = subprocess.run(
            [
                str(formatter),
                "--no_comment_checks",
                "--dry-run",
                "--header-budget-ms",
                "1",
                str(header),
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 1, result.stdout + result.stderr
        assert "exceeding the 1 ms budget" in result.stderr, result.stderr


def foundations(formatter, root):
    project = root / "foundation"
    header = project / "source/perimortem/core/data.h"
    header.parent.mkdir(parents=True)
    (project / "TETRO.project").write_text('{"name":"perimortem"}', encoding="utf-8")
    include = project / "toolchain/toolchain.h"
    include.parent.mkdir()
    include.write_text(
        "typedef __UINT8_TYPE__ U8; typedef __UINT64_TYPE__ Count; typedef __SIZE_TYPE__ CppSize;\n",
        encoding="utf-8",
    )
    source = Path("validation/data/format_native/data.h.txt").read_text(
        encoding="utf-8"
    )
    changed = source.replace("Count count", "Count   count").replace(
        "// Moves bytes", "// Moves byte ranges"
    )
    for language, standard in (("c", "c23"), ("c++", "c++23")):
        header.write_text(changed, encoding="utf-8")
        command = [
            str(formatter),
            "--no_comment_checks",
            str(header),
            "--",
            "-x" + language,
            "-std=" + standard,
            "-I" + str(project),
        ]
        result = subprocess.run(command, capture_output=True, text=True)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "->" not in header.read_text(encoding="utf-8")
        for original, replacement in (
            ("__builtin_memcpy", "__builtin_memmove"),
            ("perimortem_data_copy", "unreviewed_copy"),
            ("== 0", "== 1"),
        ):
            header.write_text(source.replace(original, replacement), encoding="utf-8")
            result = subprocess.run(command, capture_output=True, text=True)
            assert result.returncode == 1, result.stdout + result.stderr
            assert "foundational header code differs" in result.stderr, result.stderr


def headers(formatter, root):
    declarations = "namespace Sample::Core { class Point {}; }\n"
    accepted = [
        "#ifdef __cplusplus\n" + declarations + "#endif\n",
        "#if defined(__cplusplus)\n" + declarations + "#endif\n",
        "#if (__cplusplus)\n" + declarations + "#endif\n",
        "#if __cplusplus >= 201703L\n" + declarations + "#endif\n",
        "#if __cplusplus > 0\n" + declarations + "#endif\n",
        "#if !defined(__cplusplus)\nstruct point { char value; };\n#else\n"
        + declarations
        + "#endif\n",
        "#if defined(__cplusplus) && FEATURE\n" + declarations + "#endif\n",
        "#if 0\n" + declarations + "#endif\n",
        "#if FEATURE\nstruct point { char value; };\n#elif defined __cplusplus\n"
        + declarations
        + "#else\nstruct point { char value; };\n#endif\n",
        "#if defined(__cplusplus) && \\\n    (FEATURE || OTHER)\n"
        + declarations
        + "#endif\n",
    ]
    for source in accepted:
        inspect(formatter, root, "source/sample/core/point.h", source)
    rejected = [
        declarations,
        "#ifdef FEATURE\n" + declarations + "#endif\n",
        "#if defined(__cplusplus) || FEATURE\n" + declarations + "#endif\n",
        "#if __cplusplus == 0\n" + declarations + "#endif\n",
        "#if !__cplusplus != 2\n" + declarations + "#endif\n",
        "#ifdef __cplusplus\nstruct point {};\n#else\n" + declarations + "#endif\n",
    ]
    for source in rejected:
        inspect(
            formatter,
            root,
            "source/sample/core/point.h",
            source,
            "guard C++ namespaces and classes",
        )

    point = "#pragma once\nnamespace Sample::Core { struct Point {}; }\n"
    for symbol in ("_WIN32", "TOOLCHAIN_WINDOWS", "TOOLCHAIN_LINUX", "TOOLCHAIN_WASM"):
        inspect(
            formatter,
            root,
            "source/sample/core/point.hpp",
            point + f"#ifdef {symbol}\n#endif\n",
            "one target independent contract",
        )
    inspect(
        formatter,
        root,
        "source/sample/core/point.hpp",
        point + "#if 0\n#include <windows.h>\n#endif\n",
        "target independent SDK contracts",
    )
    inspect(
        formatter,
        root,
        "source/sample/core/point.hpp",
        "#pragma once\n#define TOOLCHAIN_PRIVATE_HEADER 1\n#if 0\n#include <windows.h>\n#endif\n",
    )
    inspect(
        formatter,
        root,
        "source/sample/core/point.hpp",
        "#pragma once\n#ifndef POINT_HPP\n#define POINT_HPP\n#define TOOLCHAIN_PRIVATE_HEADER 1\n#if 0\n#include <windows.h>\n#endif\n#endif\n",
    )
    inspect(
        formatter,
        root,
        "source/sample/core/point.hpp",
        point
        + "#if 0\n#define TOOLCHAIN_PRIVATE_HEADER 1\n#include <windows.h>\n#endif\n",
        "target independent SDK contracts",
    )


def prelude(formatter, root):
    project = root / "prelude"
    project.mkdir()
    descriptor = project / "TETRO.project"
    descriptor.write_text('{"name":"toolchain"}', encoding="utf-8")
    source = (
        "#pragma once\n#ifdef TOOLCHAIN_WASM\n#define PLACEMENT_AVAILABLE 1\n#endif\n"
    )
    inspect(formatter, project, "source/toolchain/toolchain.hpp", source)
    inspect(
        formatter,
        project,
        "source/toolchain/toolchain.hpp",
        source + "#if 0\n#include <windows.h>\n#endif\n",
        "target independent SDK contracts",
    )
    for relative in (
        "source/toolchain/memory/lifetime.hpp",
        "source/toolchain/other/toolchain.hpp",
    ):
        inspect(formatter, project, relative, source, "one target independent contract")
    descriptor.write_text('{"name":"other"}', encoding="utf-8")
    inspect(
        formatter,
        project,
        "source/toolchain/toolchain.hpp",
        source,
        "one target independent contract",
    )


def scale(formatter, root):
    folder = root / "source/sample/scale"
    folder.mkdir(parents=True)
    source = NOTICE + "#if 0\n\n" + "static_cast<char*>(value);\n" * 32 + "\n#endif\n"
    for index in range(64):
        (folder / f"unit_{index}.cpp").write_text(source, encoding="utf-8")
    command = [str(formatter), "--no_comment_checks", str(folder)]
    prepared = subprocess.run(command, capture_output=True, text=True, timeout=30)
    assert prepared.returncode == 1, prepared.stdout + prepared.stderr
    for jobs in (1, 4, 8):
        result = subprocess.run(
            [*command[:1], "--check", "--jobs", str(jobs), *command[1:]],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 1 and not result.stderr, (
            result.stdout + result.stderr
        )
        count = int(re.search(r"Violations: (\d+)", result.stdout).group(1))
        assert count == 2048, result.stdout
    print("Policy scale: 2048 violations across 64 files matched at 1/4/8 workers.")


if __name__ == "__main__":
    formatter = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="native-policy-") as temporary:
        root = Path(temporary)
        (root / "TETRO.project").write_text('{"name":"sample"}', encoding="utf-8")
        safety(formatter, root)
        boundaries(formatter, root)
        headers(formatter, root)
        foundations(formatter, root)
        prelude(formatter, root)
        scale(formatter, root)
    print(
        "Inactive source guards, fusion headers and public header policies passed; repeated output is stable."
    )
