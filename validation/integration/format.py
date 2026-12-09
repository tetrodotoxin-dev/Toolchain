# Copyright (c) 2023-present Matt Kaes and contributors

"""Compare four source fixtures with their formatted bytes and diagnostics."""

import importlib.util
import os
from pathlib import Path
import re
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


def report(result):
    """Separate diagnostics from the footer, checking its variable timing field."""
    assert not (result.stdout and result.stderr), result
    output = result.stderr or result.stdout
    diagnostics, separator, stats = output.partition("Format summary:\n")
    assert separator, output
    stats, separator, elapsed = stats.rpartition("\nElapsed: ")
    assert separator and re.fullmatch(r"\d+\.\d{3} s\n", elapsed), output
    return diagnostics, "Format summary:\n" + stats + "\n"


if __name__ == "__main__":
    policy_path = Path("source/bazel/rules/source_policy.py")
    specification = importlib.util.spec_from_file_location("source_policy", policy_path)
    policy = importlib.util.module_from_spec(specification)
    sys.modules[specification.name] = policy
    specification.loader.exec_module(policy)

    notice = policy.PROJECT_HEADER
    copyright = policy.COPYRIGHT_LINE
    for source in (
        "// # Tetrodotoxin\n" + copyright + "\n\nclass Value {};\n",
        "// # Toolchain\n" + copyright + "\n\nclass Value {};\n",
        copyright + "\n\nclass Value {};\n",
        "class Value {};\n",
    ):
        normalized = policy.canonicalize_header(source)
        assert normalized.startswith(notice), normalized
        assert policy.canonicalize_header(normalized) == normalized

    assert policy.canonicalize_header(
        "// Tetrodotoxin Project\r\n" + copyright + "\r\nclass Value {};\r\n"
    ).startswith(notice)
    unknown = "// Copyright (c) 2024 Another Author\nclass Value {};\n"
    assert policy.canonicalize_header(unknown) == unknown
    assert policy.header_errors(Path("value.cpp"), unknown)

    formatter = Path(
        ".bin/bin/_format_python.cmd" if os.name == "nt" else ".bin/bin/_format_python.sh"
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

        for snippet, rejected in (
            ("void f() { __builtin_unreachable(); }", True),
            ("wchar_t* text;", True),
            ("WCHAR text[32];", True),
            ('auto text = L"wide";', True),
            ("auto value = L'x';", True),
            ('auto text = LR"tag(wide)tag";', True),
            ("std::unreachable();", True),
            ("::std :: unreachable ();", True),
            ("__assume(0);", True),
            ("__assume(false);", True),
            ('auto text = u8"utf8";', False),
            ('auto text = u"utf16";', False),
            ('auto text = U"utf32";', False),
            ("auto value = 'x';", False),
            ("auto value = 0xFF'FF;", False),
            ("auto value = 1'000;", False),
            ("object.unreachable();", False),
            ("project_std::unreachable();", False),
            ('auto text = R"tag(L"wide" std::unreachable() __assume(0))tag";', False),
            ('// L"wide", LR"(wide)" and __assume(0)\nvoid f();', False),
            ('const char* text = "wchar_t __builtin_unreachable";', False),
            ("// wchar_t and __builtin_unreachable\nvoid f();", False),
        ):
            analysis = policy.SourceAnalysis(snippet)
            assert (
                bool(policy.unsafe_token_errors(source / "value.cpp", analysis))
                == rejected
            )

        for snippet, rejected in (
            ("#include <string.h>\n", True),
            ('#include "string.h"\n', True),
            ("void f() { memcpy(a, b, 4); }", True),
            ("void f() { __builtin_memmove(a, b, 4); }", True),
            ("void f() { memset(a, 0, 4); }", True),
            ("void f() { memcmp(a, b, 4); }", True),
            ('const char* text = "memcpy(a, b, 4)";', False),
            ("// memcpy(a, b, 4)\nvoid f();", False),
        ):
            analysis = policy.SourceAnalysis(snippet)
            errors = policy.raw_memory_errors(
                source / "value.cpp", root, "example", analysis
            )
            assert (
                bool(errors) == rejected
            ), snippet

        data = root / "source/perimortem/core/data.h"
        builtin = policy.SourceAnalysis("void f() { __builtin_memcpy(a, b, 4); }")
        assert not policy.raw_memory_errors(data, root, "perimortem", builtin)
        assert policy.raw_memory_errors(
            root / "source/perimortem/core/data.hpp", root, "perimortem", builtin
        )
        assert policy.raw_memory_errors(
            data,
            root,
            "perimortem",
            policy.SourceAnalysis("#include <string.h>\n"),
        )
        assert not policy.raw_memory_errors(
            source / "value.c",
            root,
            "example",
            policy.SourceAnalysis("memcpy(a, b, 4);"),
        )

        bibliotheca = root / "source/perimortem/memory/allocator/bibliotheca.cpp"
        allocator_calls = policy.SourceAnalysis(
            "mmap(a, b, c, d, e, f); VirtualAlloc(a, b, c, d);"
        )
        assert not policy.raw_allocation_errors(
            bibliotheca, root, "perimortem", allocator_calls
        )
        assert policy.raw_allocation_errors(
            bibliotheca, root, "perimortem", policy.SourceAnalysis("new Value;")
        )

        scalar = policy.SourceAnalysis("int count;")
        for name in ("toolchain.h", "toolchain.hpp"):
            assert not policy.flexible_type_errors(
                root / "source/toolchain" / name, root, "toolchain", scalar
            )

        for snippet, rejected in (
            ("value.visit([] { return 1; }, fallback);", True),
            ("value.visit([&](auto& item) { return item; }, fallback);", True),
            ("invoke([]<typename A, typename B>(A a, B b) { return a; });", True),
            ("const auto callback = [](auto& item) { return item; };", False),
            ("const auto value = [] { return 1; }();", True),
            ("values[index](argument);", False),
            ("[[nodiscard]] auto value() -> Value { return {}; }", False),
            ('const char* text = "invoke([] { return 1; })";', False),
        ):
            analysis = policy.SourceAnalysis(snippet)
            assert (
                bool(policy.lambda_errors(source / "value.cpp", analysis)) == rejected
            ), snippet
        for snippet, rejected in (
            ("// The argument is borrowed.\nclass Value {};", True),
            (
                "// The caller keeps the View storage valid until construction returns.\nclass Value {};",
                True,
            ),
            (
                "// Copies the source values into a new heap allocation.\nclass Value {};",
                False,
            ),
            ('const char* text = "borrowed";', False),
        ):
            analysis = policy.SourceAnalysis(snippet)
            assert (
                bool(policy.comment_errors(source / "value.hpp", analysis)) == rejected
            )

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
            ("value = next()", True),
            ("(value = next()) != 0", True),
            ("++index", True),
            ("index-- > 0", True),
            ("value += step", True),
            ("value <<= step", True),
            ("!write()", False),
            ("count == limit", False),
            ("count != next()", False),
            ("auto value = next(); value != 0", False),
            ("sizeof(++index)", False),
            ("ready && valid", False),
            ("ready and (valid or done)", False),
            ("(count > 0) && (count < size)", False),
            ("count <= size && count > (size >> 1)", False),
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

        # Public member aliases are associated types. Other scopes introduce
        # spelling shortcuts and must use the represented type directly.
        for snippet, rejected in (
            ("using Directory = Filesystem::Directory;", True),
            ("void f() { using Directory = Filesystem::Directory; }", True),
            ("class Value { using Base = Container::Bytes<Heap>; };", True),
            ("class Value { protected: using Base = Container::Bytes<Heap>; };", True),
            ("class Value { public: template<class T> using Allocation = Storage<T>; };", False),
            ("class Value { public: using data_type = U8; };", False),
            ("struct Value { using Callback = void (*)(); };", False),
            ("class Value { public: void f() { using Hidden = Module::Value; } };", True),
            ("// using Name = Module::Value;", False),
            ('const char* text = "using Name = Module::Value;";', False),
            ("typedef Module::Value Name;", True),
        ):
            analysis = policy.SourceAnalysis(snippet)
            assert bool(policy.alias_errors(source / "value.hpp", analysis)) == rejected, snippet

        transformations = (
            ("Value value{42};", "Value value(42);"),
            ('Value value{"text"};', 'Value value("text");'),
            ("Value value{};", "Value value = Value();"),
            ("U32 count{};", "U32 count = U32();"),
            ("Value value = {42};", "Value value = Value(42);"),
            ("Value make() { return Value{}; }", "Value make() { return Value(); }"),
            ("auto value = Module::Value{};", "auto value = Module::Value();"),
            ("auto value = Value<U32>{};", "auto value = Value<U32>();"),
            ("auto value = new Value{};", "auto value = new Value();"),
            ("auto value = ready ? Value{} : Value{};", "auto value = ready ? Value() : Value();"),
            ("take(first, Value{});", "take(first, Value());"),
            ("class Value { Value() : first{42}, second{} {} U32 first; U32 second; };", "class Value { Value() : first(42), second() {} U32 first; U32 second; };"),
            ("U8 bytes[] = {1, 2};", "U8 bytes[] = {1, 2};"),
            ("Value value = {.size = 1};", "Value value = {.size = 1};"),
            ("auto make() { return {}; }", "auto make() { return {}; }"),
            ("using Name = Module::Value; Name value;", " Module::Value value;"),
            ("class Value { using Base = Container::Bytes<Heap>; void f() { Base::clear(); } };", "class Value {  void f() { Container::Bytes<Heap>::clear(); } };"),
            ("using A = Module::Value; using B = A; B value;", "  Module::Value value;"),
            ('using Name = Module::Value; const char* text = "Name"; Name value;', ' const char* text = "Name"; Module::Value value;'),
            ("using Name = Module::Value; void f() { U32 Name = 0; }", "using Name = Module::Value; void f() { U32 Name = 0; }"),
            ("class Value { public: using data_type = U32; };", "class Value { public: using data_type = U32; };"),
            ("using Pointer = Value*; const Pointer value;", "using Pointer = Value*; const Pointer value;"),
            ("using Pair = Module::Pair<A, B>; TYPE(Pair);", "using Pair = Module::Pair<A, B>; TYPE(Pair);"),
            ("// Value value{42};", "// Value value{42};"),
            ('const char* text = "Value value{42}";', 'const char* text = "Value value{42}";'),
        )
        for original, expected in transformations:
            actual = original
            while True:
                expanded = policy.expand_aliases(source / "value.cpp", policy.SourceAnalysis(actual))
                if expanded == actual:
                    break
                actual = expanded
            actual = policy.parenthesize_initializers(source / "value.cpp", policy.SourceAnalysis(actual))
            assert actual == expected, (original, actual, expected)
            repeated = policy.parenthesize_initializers(source / "value.cpp", policy.SourceAnalysis(actual))
            assert repeated == actual, (actual, repeated)
        declaration = "class Value { using Hidden = Module::Value; auto f() -> Hidden; };"
        assert policy.expand_aliases(source / "value.hpp", policy.SourceAnalysis(declaration)) == declaration

        for snippet in (
            "#ifdef HOST\n#include <one.h>\n#elifdef OTHER\n#include <two.h>\n#endif\n",
            "#ifndef GUARD\n#define GUARD\n#ifdef INNER\n#endif\n#endif\n",
        ):
            analysis = policy.SourceAnalysis(snippet)
            assert policy.preprocessor_violations(snippet)
            selected = source / "spacing.hpp"
            selected.write_text(snippet, encoding="utf-8")
            fixed = policy.format_source(selected, analysis).source
            assert not policy.preprocessor_violations(fixed), fixed
            assert policy.format_source(selected, policy.SourceAnalysis(fixed)).source == fixed
            selected.unlink()
        guard = "#ifndef EXAMPLE_H\n#define EXAMPLE_H\n\n#endif\n"
        assert not policy.preprocessor_violations(guard)
        assert not policy.preprocessor_violations('auto text = R"tag(\n#ifdef DATA\n#endif\n)tag";\n')

        shutil.copyfile(fixtures / "project.tpl", root / "TETRO.project")
        qualified = source / "qualified.cpp"
        qualified.write_text(
            "auto inspect(Example::Module::View::Path path) "
            "-> Example::Module::View::Path { return path; }\n"
            "auto observe(Example::Module::View::Bytes name = {}) "
            "-> void { consume(name); }\n"
            "auto capture() -> Example::Module::Vector<"
            "Example::Module::Bytes<512>, 5> { return make(); }\n",
            encoding="utf-8",
        )
        for options in ([], ["--no_comment_checks"]):
            run(formatter, root, *options, str(qualified))
            assert "Example::Module::View::Path" in qualified.read_text(
                encoding="utf-8"
            )
            assert "-> void {" in qualified.read_text(encoding="utf-8")
            assert ", 5> {" in qualified.read_text(encoding="utf-8")

        qualified.write_text(
            "using Example::Module::View::Path;\n"
            "auto inspect(Path path) -> Path { return path; }\n",
            encoding="utf-8",
        )
        rejected = run(formatter, root, "--no_comment_checks", str(qualified), status=1)
        assert "selective import" in rejected.stderr, rejected.stderr
        qualified.unlink()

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
        for expression, diagnostic in (
            ("ready() && valid", "compound if conditions use named results"),
            ("value = next()", "if conditions compare values"),
        ):
            condition.write_text(
                '#include "value.hpp"\nusing namespace Example::Module;\n'
                "auto check() -> void { if (" + expression + ") {} }\n",
                encoding="utf-8",
            )
            result = run(
                formatter, root, "--no_comment_checks", str(condition), status=1
            )
            assert diagnostic in result.stderr, result.stderr
        condition.unlink()
        shortcuts = source / "shortcuts.cpp"
        for snippet, diagnostic in (
            (
                "auto value = __builtin_unreachable();",
                "__builtin_unreachable is forbidden",
            ),
            ("wchar_t* text = nullptr;", "wchar_t is forbidden"),
            ("WCHAR text[32];", "WCHAR is forbidden"),
            ('auto text = LR"(wide)";', "wide literals are forbidden"),
            ("std::unreachable();", "std::unreachable is forbidden"),
            ("__assume(0);", "__assume(0) is forbidden"),
            ("value.visit([] { return 1; }, fallback);", "assign lambda callbacks"),
        ):
            shortcuts.write_text(
                '#include "value.hpp"\nusing namespace Example::Module;\n'
                + "auto check() -> void { "
                + snippet
                + " }\n",
                encoding="utf-8",
            )
            for options in ([], ["--no_comment_checks"]):
                result = run(formatter, root, *options, str(shortcuts), status=1)
                assert diagnostic in result.stderr, result.stderr
        shortcuts.unlink()
        for extension in ("c", "h", "hpp"):
            private = source / ("private." + extension)
            private.write_text(
                "#define TOOLCHAIN_PRIVATE_HEADER 1\nwchar_t* text;\n"
                'const void* label = L"wide";\n',
                encoding="utf-8",
            )
            result = run(formatter, root, "--no_comment_checks", str(private), status=1)
            assert "wchar_t is forbidden" in result.stderr, result.stderr
            assert "wide literals are forbidden" in result.stderr, result.stderr
            private.unlink()
        for extension in ["cpp", "hpp"]:
            shutil.copyfile(
                fixtures / ("before." + extension + ".tpl"),
                source / ("value." + extension),
            )

        for arguments in [["--check"], [], ["--all"], ["--check", "--all"]]:
            result = run(formatter, root, *arguments)
            diagnostics, stats = report(result)
            assert not diagnostics, diagnostics
            assert "Violations: 0 (errors: 0, warnings: 0)" in stats, stats
            assert "Comment quality:" in stats, stats
            for extension in ["cpp", "hpp"]:
                assert (source / ("value." + extension)).read_bytes() == (
                    fixtures / ("after." + extension + ".tpl")
                ).read_bytes()

        automatic = source / "automatic.cpp"
        automatic.write_text(
            '#include "example/module/value.hpp"\n'
            'using namespace Example::Module;\n'
            'auto make() -> Value { using Selected = Value; return Selected{}; }\n'
            '#ifdef HOST\nconst U32 number{42};\n#else\nconst U32 number{7};\n#endif\n',
            encoding="utf-8",
        )
        run(formatter, root, "--no_comment_checks", str(automatic))
        fixed = automatic.read_bytes()
        assert b"using Selected" not in fixed
        assert b"return Value();" in fixed
        assert b"number(42)" in fixed and b"number(7)" in fixed
        assert not policy.preprocessor_violations(fixed.decode("utf-8"))
        run(formatter, root, "--no_comment_checks", str(automatic))
        assert automatic.read_bytes() == fixed
        automatic.unlink()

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

        header.write_text(
            canonical.replace(
                "// Value retains", "// The argument is borrowed.\n// Value retains"
            ),
            encoding="utf-8",
            newline="\n",
        )
        result = run(formatter, root, str(header), status=1)
        assert (
            "borrowed is prohibited comment terminology" in result.stderr
        ), result.stderr
        run(formatter, root, "--no_comment_checks", str(header))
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

        diagnostics, stats = report(result)
        assert (diagnostics + stats).replace(str(root), "<workspace>").replace(
            "\\", "/"
        ) == (fixtures / "errors.txt").read_text(encoding="utf-8"), result.stderr

        quiet = run(
            formatter,
            root,
            "--check",
            "source/example/module/broken.cpp",
            "source/example/module/broken.hpp",
            status=1,
        )
        assert report(quiet) == ("", stats), quiet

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
        diagnostics, stats = report(result)
        assert "Violations: 5 (errors: 5, warnings: 0)" in stats, stats
        quiet = run(
            formatter,
            root,
            "--check",
            "--no_comment_checks",
            "source/example/module/broken.cpp",
            "source/example/module/broken.hpp",
            status=1,
        )
        assert report(quiet) == ("", stats), quiet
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

        incomplete = source / "incomplete.cpp"
        incomplete.write_text("auto check() -> void {\n  if (\n", encoding="utf-8")
        result = run(formatter, root, "--no_comment_checks", str(incomplete), status=1)
        diagnostics, stats = report(result)
        assert "Clang-format failures: 1" in stats, result
        quiet = run(
            formatter, root, "--check", "--no_comment_checks", str(incomplete), status=1
        )
        assert report(quiet) == ("", stats), quiet
        incomplete.unlink()

        # More than one worker must retain every finding without printing it.
        batch = [source / f"private{index}.c" for index in range(64)]
        for path in batch:
            path.write_text("WCHAR text[32];\n", encoding="utf-8")
        result = run(
            formatter,
            root,
            "--check",
            "--no_comment_checks",
            *map(str, batch),
            status=1,
        )
        diagnostics, stats = report(result)
        assert not diagnostics, diagnostics
        assert "Files: 64" in stats, stats
        assert "Violations: 64 (errors: 64, warnings: 0)" in stats, stats

    print(
        "Four formatter fixtures matched expected bytes and diagnostics; repeat formatting preserved the output."
    )
