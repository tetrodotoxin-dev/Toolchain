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
        headers(formatter, root)
        scale(formatter, root)
    print(
        "Inactive source guards, fusion headers and public header policies passed; repeated output is stable."
    )
