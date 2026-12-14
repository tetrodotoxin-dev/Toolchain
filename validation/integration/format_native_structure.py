# Copyright (c) 2023-present Matt Kaes and contributors

"""Check configured compiler inputs and source ownership on independent files."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def run(formatter, root, relative, text, *options, expected=0, compiler=()):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    result = subprocess.run(
        [str(formatter), "--no_comment_checks", *options, str(path), "--", "-std=c++23", "-xc++", "-I" + str(root / "source"), *compiler],
        capture_output=True, text=True, encoding="utf-8",
    )
    assert result.returncode == expected, result.stdout + result.stderr
    return result.stdout + result.stderr


def main(formatter, database, resource):
    records = json.loads(database.read_text(encoding="utf-8"))
    assert len(records) == 2, records
    for record in records:
        path = Path(record["directory"]) / record["file"]
        assert path.is_file(), path
        result = subprocess.run(
            [str(formatter), "--no_comment_checks", "--dry-run", "--compile-commands", str(database.parent), str(path)],
            capture_output=True, text=True, encoding="utf-8",
        )
        assert "source analysis failed" not in result.stderr, result.stdout + result.stderr
        assert "error:" not in result.stderr, result.stdout + result.stderr
        assert result.returncode in (0, 1), result.stdout + result.stderr
        assert not path.with_name(path.name + ".format.o").exists()

    with tempfile.TemporaryDirectory(prefix="native-structure-") as temporary:
        root = Path(temporary)
        (root / "TETRO.project").write_text('{"name":"sample"}', encoding="utf-8")
        header = "source/sample/core/point.hpp"
        valid = "#pragma once\nnamespace Sample::Core { struct Point {}; }\n"
        result = run(formatter, root, header, valid)
        assert "public header" not in result and "header must define" not in result, result
        result = run(formatter, root, header,
            "#pragma once\nnamespace Sample::Core {\n"
            "class Point { public: static auto make() -> Point; };\n"
            "auto validate(Point) -> bool;\n"
            "template <typename T> auto copy(T value) -> T { return value; }\n"
            "}\n", expected=1)
        assert result.count("C++ headers place functions on their owning type") == 2, result
        result = run(formatter, root, header,
            "#pragma once\nnamespace Sample::Core { class Point {}; }\n"
            'consteval auto operator""_point(char) -> Sample::Core::Point { return {}; }\n')
        assert "C++ headers place functions on their owning type" not in result, result
        result = run(formatter, root, header,
            "#pragma once\n#define TOOLCHAIN_PRIVATE_HEADER 1\n"
            "namespace Sample::Core { static auto helper() -> bool { return true; } }\n",
            expected=1)
        assert "C++ headers place functions on their owning type" in result, result
        result = run(formatter, root, "source/sample/core/abi/point.h",
            "extern \"C\" auto sample_make_point() -> bool;\n")
        assert "C++ headers place functions on their owning type" not in result, result
        result = run(formatter, root, header, "#pragma once\nnamespace Sample::Other { struct Wrong {}; }\n", expected=1)
        assert "namespace is Sample::Core" in result and "primary type is Point" in result, result
        result = run(formatter, root, header, "// #pragma once\nnamespace Sample::Core { struct Point {}; }\n", expected=1)
        assert "public C++ headers begin with #pragma once" in result, result
        result = run(formatter, root, header, "#pragma once\nnamespace Sample::Core { enum class Point { Origin }; }\n")
        assert "header must define" not in result and "public header" not in result, result
        result = run(formatter, root, header,
            "#pragma once\nnamespace Sample::Core { template<class T> struct Point {}; "
            "template<class T> struct Point<T*> { struct Nested {}; }; }\n")
        assert "header must define" not in result and "public header" not in result, result
        result = run(formatter, root, header,
            "#pragma once\n// #define TOOLCHAIN_PRIVATE_HEADER 1\n"
            "namespace Sample::Core { struct Point {}; struct Extra {}; }\n", expected=1)
        assert "found 2" in result, result
        run(formatter, root, "source/declarations.h",
            "#ifdef __cplusplus\nnamespace Sample::Core::Detail { struct Value {}; }\n#endif\n")
        result = run(formatter, root, header,
            '#pragma once\n#include "declarations.h"\n#define TOOLCHAIN_PRIVATE_HEADER 1\n', expected=1)
        assert "once before includes" in result, result
        result = run(formatter, root, header,
            '#pragma once\n#include "declarations.h"\nusing namespace Sample::Core;\n'
            'namespace Sample::Core { struct Point {}; }\n', expected=1)
        assert "headers express namespace ownership" in result, result
        result = run(formatter, root, header,
            '#define TOOLCHAIN_PRIVATE_HEADER 1\n#undef TOOLCHAIN_PRIVATE_HEADER\n'
            'namespace Sample::Core { struct Point {}; }\n', expected=1)
        assert "not redefined or undefined" in result, result
        source = "source/sample/core/usage.cpp"
        result = run(formatter, root, source,
            '#include "declarations.h"\nusing namespace Sample::Core;\n'
            'static auto helper() -> bool { return true; }\n')
        assert "implementation imports" not in result and "owning type" not in result, result
        result = run(formatter, root, source,
            '#include "declarations.h"\nusing namespace Sample::Core::Detail;\n'
            'using Sample::Core::Detail::Value;\nnamespace Short = Sample::Core;\n', expected=1)
        assert "implementation imports use" in result, result
        assert "selective imports hide" in result and "namespace aliases hide" in result, result
        result = run(formatter, root, "source/sample/core/scope.cpp", "namespace Sample::Core {}\n", expected=1)
        assert "implementation namespace access" in result, result
        run(formatter, root, header, valid)
        result = run(formatter, root, "source/sample/core/point.cpp",
            '#include "declarations.h"\n#include "sample/core/point.hpp"\n', expected=1)
        assert "implementation begins with its matching header" in result, result
        result = run(formatter, root, header,
            '#pragma once\n#include <stddef.h>\nnamespace Sample::Core { struct Point {}; }\n',
            compiler=["-isystem", str(resource)])
        assert "public header" not in result and "system includes" not in result, result
        result = run(formatter, root, header,
            '#pragma once\n#include <vector>\nnamespace Sample::Core { struct Point {}; }\n', expected=1)
        assert "system includes use C headers" in result, result

        prefix = root / "implementation_prefix.hpp"
        prefix.write_text("#error An implementation PCH leaked into header analysis.\n", encoding="utf-8")
        needed = root / "needed.h"
        needed.write_text("#define NEEDED 7\n", encoding="utf-8")
        point = root / header
        point.write_text("#pragma once\nstatic_assert(NEEDED == 7);\nnamespace Sample::Core { struct Point {}; }\n", encoding="utf-8")
        result = subprocess.run([
            str(formatter), "--no_comment_checks", "--dry-run", str(point), "--", "--driver-mode=cl", "/std:c++latest", "/TP",
            "/Yu" + str(prefix), "/FI" + str(prefix), "/FI" + str(needed), "/Fpmissing.pch",
        ], capture_output=True, text=True)
        assert "source analysis failed" not in result.stderr, result.stdout + result.stderr
        assert "An implementation PCH leaked" not in result.stderr, result.stdout + result.stderr
        assert result.returncode in (0, 1), result.stdout + result.stderr

        result = subprocess.run([
            str(formatter), "--no_comment_checks", "--dry-run", str(point), "--",
            "-std=c++23", "-xc++", "-include-pch", str(root / "missing.pch"),
            "-include", str(prefix), "-include", str(needed),
        ], capture_output=True, text=True)
        assert result.returncode in (0, 1), result.stdout + result.stderr
        assert "An implementation PCH leaked" not in result.stderr, result.stdout + result.stderr
        assert "source analysis failed" not in result.stderr, result.stdout + result.stderr

        # CPP analysis must retain both forced includes while ignoring the
        # build compiler's PCH. A missing PCH makes accidental loading fail.
        prefix.write_text("#define PREFIX_VALUE 11\n", encoding="utf-8")
        implementation = root / "source/sample/core/configured.cpp"
        implementation.write_text(
            "static_assert(PREFIX_VALUE == 11);\nstatic_assert(NEEDED == 7);\n",
            encoding="utf-8",
        )
        missing_pch = root / "missing.pch"
        for creation in ("/Yu", "/Yc"):
            for separate in (False, True):
                options = (
                    [creation, str(prefix), "/Fp", str(missing_pch), "/FI", str(prefix)]
                    if separate else
                    [creation + str(prefix), "/Fp" + str(missing_pch), "/FI" + str(prefix)]
                )
                result = subprocess.run([
                    str(formatter), "--no_comment_checks", "--dry-run", str(implementation),
                    "--", "--driver-mode=cl", "/std:c++latest", "/TP",
                    *options, "/FI" + str(needed),
                ], capture_output=True, text=True)
                assert result.returncode in (0, 1), result.stdout + result.stderr
                assert "source analysis failed" not in result.stderr, result.stdout + result.stderr
                assert "error:" not in result.stderr, result.stdout + result.stderr
                assert not missing_pch.exists()

        result = subprocess.run([
            str(formatter), "--no_comment_checks", "--dry-run", str(implementation),
            "--", "-std=c++23", "-xc++", "-include-pch", str(missing_pch),
            "-include", str(prefix), "-include", str(needed),
        ], capture_output=True, text=True)
        assert result.returncode in (0, 1), result.stdout + result.stderr
        assert "source analysis failed" not in result.stderr, result.stdout + result.stderr
        assert "error:" not in result.stderr, result.stdout + result.stderr
        assert not missing_pch.exists()

        # A discovered database applies only to this workspace's source tree.
        # Standalone snippets retain the explicit compiler arguments they supply.
        directory = root / ".bin/bin/_format_commands"
        directory.mkdir(parents=True)
        path = root / "source/sample/core/configured.cpp"
        path.write_text("#if PICKED != 17\n#error Missing configuration.\n#endif\n", encoding="utf-8")
        (directory / "compile_commands.json").write_text(json.dumps([
            {"directory": str(root), "file": str(path), "arguments": ["clang++", "-DPICKED=17", "-c", str(path), "-o", "unused.o"]},
        ]), encoding="utf-8")
        environment = dict(os.environ, BUILD_WORKSPACE_DIRECTORY=str(root))
        result = subprocess.run([str(formatter), "--no_comment_checks", "--dry-run", str(path)], env=environment, capture_output=True, text=True)
        assert "Missing configuration" not in result.stderr and "source analysis failed" not in result.stderr, result.stdout + result.stderr


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
