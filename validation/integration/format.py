# Copyright (c) 2023-present Matt Kaes and contributors

"""Compare four source fixtures with their formatted bytes and diagnostics."""

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def run(formatter, root, *arguments, status=0):
    result = subprocess.run(
        [str(formatter), *arguments],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=dict(os.environ, BUILD_WORKSPACE_DIRECTORY=str(root)),
    )

    assert result.returncode == status, result.stdout + result.stderr
    return result


if __name__ == "__main__":
    policy_path = Path("source/bazel/rules/source_policy.py")
    specification = importlib.util.spec_from_file_location("source_policy", policy_path)
    policy = importlib.util.module_from_spec(specification)
    sys.modules[specification.name] = policy
    specification.loader.exec_module(policy)

    formatter = Path(
        ".bin/bin/format.cmd" if os.name == "nt" else ".bin/bin/format.sh"
    ).resolve()

    fixtures = Path("validation/data/format")
    with tempfile.TemporaryDirectory(prefix="toolchain-format-\u0101-") as temporary:
        root = Path(temporary)
        source = root / "source/example/module"
        source.mkdir(parents=True)
        for declaration, rejected in (
            ("class Value { friend class Consumer; };", True),
            ("class Value { friend\nstruct Consumer; };", True),
            ("class Value { friend Base; };", True),
            ("class Value { template <class T> friend class Consumer; };", True),
            ("class Value { friend auto inspect(const Value&) -> void; };", True),
            ("class Value {};", False),
            ('class Value { const char* label = "friend"; };', False),
            (
                'class Value { const char* label = R"tag(friend /* text */)tag"; };',
                False,
            ),
            ("class Value { /* friend */ };", False),
            ("// friend describes access.\nclass Value {};", False),
            ("class Consumer;", True),
        ):
            analysis = policy.SourceAnalysis(declaration)
            errors = policy.declaration_errors(
                source / "value.hpp", root, "example", declaration, analysis.code
            )

            assert bool(errors) == rejected, (declaration, errors)
            if "friend" in analysis.code:
                assert any(
                    "friend declarations are forbidden" in error for error in errors
                ), errors

        for expression, rejected in (
            ("ready && write()", True),
            ("write() || close()", True),
            ("ready() && valid", True),
            ("ready && (object.get_value() > 0)", True),
            ("ready && invoke<Value<Other>>()", True),
            ("ready() && 1 > 0", True),
            ("ready and write()", True),
            ("Result{write()} && valid", True),
            ("ready && (++index < size)", True),
            ("ready && (value = next)", True),
            ("!write()", False),
            ("ready && valid", False),
            ("ready and (valid or done)", False),
            ("(count > 0) && (count < size)", False),
            ("ready && sizeof(call())", False),
            ("ready && noexcept(call())", False),
            ("query<Value&&>()", False),
            ("predicate([] { return left && right; })", False),
        ):
            analysis = policy.SourceAnalysis("if (" + expression + ") {}")
            errors = policy.condition_errors(source / "value.cpp", analysis)
            assert bool(errors) == rejected, (expression, errors)
        assert not policy.condition_errors(
            source / "value.cpp",
            policy.SourceAnalysis("if constexpr (test<Type>() && valid) {}"),
        )

        shutil.copyfile(fixtures / "project.tpl", root / "TETRO.project")
        forbidden = source / "friend.hpp"
        forbidden.write_text(
            "#pragma once\nnamespace Example::Module {\n"
            "class Friend { friend class Consumer; };\n}\n",
            encoding="utf-8",
        )
        for options in ([], ["--no_comment_checks"]):
            result = run(formatter, root, *options, str(forbidden), status=1)
            assert "friend declarations are forbidden" in result.stderr, result.stderr
        forbidden.unlink()
        condition = source / "condition.cpp"
        condition.write_text(
            '#include "value.hpp"\nusing namespace Example::Module;\n'
            "auto check() -> void { if (ready() && valid) {} }\n",
            encoding="utf-8",
        )
        result = run(formatter, root, "--no_comment_checks", str(condition), status=1)
        assert (
            "compound if conditions use named results" in result.stderr
        ), result.stderr
        condition.unlink()
        for extension in ["cpp", "hpp"]:
            shutil.copyfile(
                fixtures / ("before." + extension + ".tpl"),
                source / ("value." + extension),
            )

        for arguments in [[], ["--all"]]:
            run(formatter, root, *arguments)
            for extension in ["cpp", "hpp"]:
                assert (source / ("value." + extension)).read_bytes() == (
                    fixtures / ("after." + extension + ".tpl")
                ).read_bytes()

        header = source / "value.hpp"
        canonical = header.read_text(encoding="utf-8")
        header.write_text(
            canonical.replace(
                "// Value retains",
                "// This helper simply provides a robust solution.\n// Value retains",
            ),
            encoding="utf-8",
            newline="\n",
        )

        run(formatter, root, str(header), status=1)

        result = run(formatter, root, "--no_comment_checks", str(header))
        assert "Comment quality:" not in result.stdout and not result.stderr, (
            result.stdout + result.stderr
        )

        header.write_text(canonical, encoding="utf-8", newline="\n")
        for extension in ["cpp", "hpp"]:
            shutil.copyfile(
                fixtures / ("invalid.before." + extension + ".tpl"),
                source / ("broken." + extension),
            )

        result = run(
            formatter,
            root,
            "source/example/module/broken.cpp",
            "source/example/module/broken.hpp",
            status=1,
        )

        assert result.stderr.replace(str(root), "<workspace>").replace("\\", "/") == (
            fixtures / "errors.txt"
        ).read_text(encoding="utf-8"), result.stderr

        result = run(
            formatter,
            root,
            "--no_comment_checks",
            "source/example/module/broken.cpp",
            "source/example/module/broken.hpp",
            status=1,
        )

        assert "comment quality" not in result.stderr.lower(), result.stderr
        assert "raw allocation is restricted" in result.stderr, result.stderr
        for extension in ["cpp", "hpp"]:
            assert (source / ("broken." + extension)).read_bytes() == (
                fixtures / ("invalid.after." + extension + ".tpl")
            ).read_bytes()

        run(formatter, root, "--export-configuration", ".vscode/.clang-format")

        configuration = (root / ".vscode/.clang-format").read_bytes()
        assert (
            configuration.index(b"toolchain/")
            < configuration.index(b"runtime/")
            < configuration.index(b"foundation/")
        )

        assert not (root / ".clang-format").exists()

        nested = root / "source/source/lexical/code.hpp"
        nested.parent.mkdir(parents=True)
        nested.write_text(
            "#pragma once\n\nnamespace Source::Lexical {\nclass Code {};\n}\n",
            encoding="utf-8",
        )
        run(formatter, root, "--no_comment_checks", str(nested))
        nested.write_text(
            nested.read_text(encoding="utf-8").replace("Source::Lexical", "Lexical"),
            encoding="utf-8",
        )
        result = run(formatter, root, "--no_comment_checks", str(nested), status=1)
        assert (
            "public header namespaces match 'Source::Lexical'" in result.stderr
        ), result.stderr

        hybrid = source / "status.h"
        hybrid.write_text(
            "#ifndef EXAMPLE_STATUS_H\n#define EXAMPLE_STATUS_H\n"
            '#include "toolchain/toolchain.h"\n'
            "#ifdef __cplusplus\nnamespace Example::Module {\n"
            "enum class Status : U8 { Ready };\n}\n"
            "#if FEATURE\nclass Reader {};\n#else\nclass Writer {};\n#endif\n"
            "#else\ntypedef U8 status;\n#endif\n"
            "#if !defined(__cplusplus)\ntypedef status result;\n"
            "#else\nclass Result {};\n#endif\n#endif\n",
            encoding="utf-8",
        )
        run(formatter, root, "--no_comment_checks", str(hybrid))

        # Each spelling leaves a declaration visible in at least one C build.
        for exposed in (
            "namespace Exposed {}",
            "#ifdef __cplusplus\n#else\nclass Exposed {};\n#endif",
            "#ifdef __cplusplus\n#elif FEATURE\nclass Exposed {};\n#endif",
            "#ifdef __cplusplus\n#endif\nenum class Exposed {};",
            "#if defined(__cplusplus) || \\\n    FEATURE\nclass Exposed {};\n#endif",
        ):
            hybrid.write_text(exposed + "\n", encoding="utf-8")
            result = run(formatter, root, "--no_comment_checks", str(hybrid), status=1)
            line = next(
                i
                for i, text in enumerate(hybrid.read_text().splitlines(), 1)
                if "Exposed" in text
            )
            assert (
                f":{line}: guard C++ namespaces and classes" in result.stderr
            ), result.stderr

    print(
        "Four formatter fixtures matched expected bytes and diagnostics; repeat formatting preserved the output."
    )
