# Copyright (c) 2023-present Matt Kaes and contributors

"""Exercise native source rewrites and diagnostics on independent files."""

from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile


def run(formatter, path, *options, expected=0, compiler=()):
    result = subprocess.run(
        [str(formatter), "--no_comment_checks", *options, str(path), "--", "-std=c++23", "-xc++", *compiler],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == expected, result.stdout + result.stderr
    return result.stdout + result.stderr


def macro_comments(formatter, root):
    path = root / "macro_comments.cpp"
    source = (
        "void action();\n"
        "#define RUN() do { /* Body context. */ action(); } while (false)\n"
        "#define FORWARD() RUN()\n"
        "#define PASS(expression) expression\n"
    )
    expected = []
    for control, ending in (
        ("if (ready) { action(); }", "}"),
        ("for (int index = 0; index < 1; ++index) { action(); }", "}"),
        ("do { action(); } while (ready);", "} while (ready);"),
        ("if (ready) action();", "}"),
        ("{ action(); }", "}"),
        ("try { action(); } catch (...) { action(); }", "}"),
        ("if (ready) { action(); } // Previous context.", "}  // Previous context."),
    ):
        for block in (False, True):
            for gap in ("", "\n"):
                for invocation in ("RUN();", "FORWARD();", "PASS(action());"):
                    index = len(expected)
                    comment = (
                        f"/* Case {index}.\n * Code context. */"
                        if block
                        else f"// Case {index}.\n// Code context."
                    )
                    source += (
                        f"auto case_{index}(bool ready) -> void {{\n{control}\n"
                        f"{comment}\n{gap}{invocation}\n}}\n"
                    )
                    indented = (
                        comment.replace("\n", "\n  ") if block else f"// Case {index}. Code context."
                    )
                    expected.append(f"{ending}\n\n  {indented}\n  {invocation}")
    source += (
        "auto first() -> void {\n// First context.\nRUN();\n}\n"
        "auto direct(bool ready) -> void {\nif (ready) { action(); }\nRUN();\n}\n"
        "auto trailing(bool ready) -> void {\nif (ready) { action(); } "
        "// Trailing context.\nRUN();\n}\n"
        "auto guarded(bool ready) -> void {\nif (ready) { action(); }\n"
        "#if 1\n// Guard context.\n\nRUN();\n#endif\n}\n"
    )
    path.write_text(source, encoding="utf-8")
    run(formatter, path)
    formatted = path.read_text(encoding="utf-8")
    for snippet in expected:
        assert snippet in formatted, snippet + "\n" + formatted
    assert "auto first() -> void {\n  // First context.\n  RUN();" in formatted
    assert "}\n\n  RUN();" in formatted
    assert "}  // Trailing context.\n\n  RUN();" in formatted
    assert "#if 1\n\n  // Guard context.\n  RUN();\n\n#endif" in formatted
    assert "/* Body context. */" in formatted
    run(formatter, path, "--check")
    assert path.read_text(encoding="utf-8") == formatted
    print(f"Macro paragraphs: {len(expected)} cases and repeated formatting passed.")


def timing_checks(formatter, root):
    fast = root / "timing_fast.hpp"
    fast.write_text(
        '#pragma message("timing normal probe")\nstruct Fast {};\n', encoding="utf-8"
    )
    diagnostic = run(formatter, fast)
    assert diagnostic.count("warning: timing normal probe") == 1, diagnostic

    paths = []
    for name in ("A", "B"):
        path = root / f"timing_{name}.hpp"
        path.write_text(
            f'#pragma message("timing {name} probe")\nstruct Timed{name} {{\n'
            + "".join(f"int field_{index};\n" for index in range(6000))
            + "};\n",
            encoding="utf-8",
        )
        run(formatter, path)
        paths.append(path)
    original = [path.read_bytes() for path in paths]
    for jobs, reporting in ((1, []), (4, ["--check"])):
        result = subprocess.run(
            [str(formatter), "--no_comment_checks", "--dry-run", "--jobs", str(jobs),
             "--header-budget-ms", "1", *reporting, *map(str, paths), "--", "-std=c++23"],
            capture_output=True, text=True, encoding="utf-8",
        )
        assert result.returncode == 1, result.stdout + result.stderr
        assert "Violations: 2" in result.stdout, result.stdout
        if reporting:
            assert not result.stderr, result.stderr
        else:
            assert re.findall(r"warning: timing ([AB]) probe", result.stderr) == ["A", "B", "A", "B"], result.stderr
            assert result.stderr.count("header parsing took") == 2, result.stderr
        assert [path.read_bytes() for path in paths] == original
    print("Header timing: normal parses run once; overruns confirm after the batch.")


def main(formatter):
    with tempfile.TemporaryDirectory(prefix="tetro-native-format-") as temporary:
        root = Path(temporary)

        macro_comments(formatter, root)
        timing_checks(formatter, root)

        dependent = root / "dependent.cpp"
        dependent.write_text(
            "template<class T> struct Parenthesized { T value; "
            "Parenthesized(T input) : value(input) {} };\n"
            "template<class T> struct Braced { T value; "
            "Braced(T input) : value{input} {} };\n"
            "template<unsigned N> struct Storage { unsigned char bytes[N]{}; };\n",
            encoding="utf-8",
        )
        run(formatter, dependent)
        expanded = dependent.read_text(encoding="utf-8")
        assert expanded.count(": value(input)") == 2, expanded
        assert "bytes[N]{};" in expanded, expanded

        shared = root / "a.hpp"
        consumer = root / "b.cpp"
        for jobs in (1, 4):
            shared.write_text("using Shortcut = int;\nstruct Shared {};\n", encoding="utf-8")
            consumer.write_text('#include "a.hpp"\nShortcut use(Shortcut value) { return value; }\n', encoding="utf-8")
            result = subprocess.run(
                [str(formatter), "--no_comment_checks", "--jobs", str(jobs), str(shared), str(consumer), "--", "-std=c++23"],
                capture_output=True, text=True, encoding="utf-8",
            )
            assert result.returncode == 0, result.stdout + result.stderr
            assert "Shortcut" not in shared.read_text(encoding="utf-8")

        database = root / "database"
        database.mkdir()
        (database / "include").mkdir()
        (database / "include" / "value.h").write_text("struct Value {};\n", encoding="utf-8")
        first = database / "first.cpp"
        second = database / "second.cpp"
        first.write_text('#include "value.h"\nstatic_assert(SELECTED == 1);\n', encoding="utf-8")
        second.write_text('#include "value.h"\nstatic_assert(SELECTED == 2);\n', encoding="utf-8")
        (database / "first.rsp").write_text('-std=c++23 -Iinclude -DSELECTED=1 -c first.cpp -o first.obj', encoding="utf-8")
        (database / "compile_commands.json").write_text(json.dumps([
            {"directory": str(database), "file": str(first), "arguments": ["clang++", "@first.rsp"]},
            {"directory": str(database), "file": str(second), "arguments": ["clang-cl.exe", "/std:c++latest", "/Iinclude", "/DSELECTED=2", "/c", str(second), "/Fosecond.obj"]},
        ]), encoding="utf-8")
        for options in [[], ["--check"]]:
            result = subprocess.run(
                [str(formatter), "--no_comment_checks", *options, "--compile-commands", str(database), str(first), str(second)],
                capture_output=True, text=True, encoding="utf-8",
            )
            assert result.returncode == 0, result.stdout + result.stderr
        inherited = database / "first.hpp"
        inherited.write_text('#include "value.h"\nstatic_assert(SELECTED == 1);\nstruct Header {};\n', encoding="utf-8")
        result = subprocess.run([str(formatter), "--no_comment_checks", "--compile-commands", str(database), str(inherited)], capture_output=True, text=True)
        assert result.returncode == 0, result.stdout + result.stderr
        assert not (database / "first.obj").exists()
        assert not (database / "second.obj").exists()

        c_source = root / "native.c"
        c_source.write_text("typedef int S32;\nint use(int value) { return value; }\n", encoding="utf-8")
        fusion = root / "fusion.h"
        fusion.write_text(
            "#ifndef FUSION_H\n#define FUSION_H\ntypedef int S32;\n"
            "#ifdef __cplusplus\nclass Value { public: int get() const { return 1; } };\n"
            "#else\nstruct first { int value; }; struct second { int value; };\n#endif\n#endif\n",
            encoding="utf-8",
        )
        for source in [c_source, fusion]:
            for options in [[], ["--check"]]:
                result = subprocess.run([str(formatter), "--no_comment_checks", *options, str(source)], capture_output=True, text=True)
                assert result.returncode == 0, result.stdout + result.stderr
        assert "S32 use(S32 value)" in c_source.read_text(encoding="utf-8")
        run(formatter, fusion)
        run(formatter, fusion, "--check")
        assert "auto get() const -> S32" in fusion.read_text(encoding="utf-8")
        abi = root / "abi.h"
        abi.write_text("typedef struct record { int count; } record;\n", encoding="utf-8")
        run(formatter, abi)
        assert "typedef struct record" in abi.read_text(encoding="utf-8")
        run(formatter, abi, "--check")

        results = root / "returns.cpp"
        results.write_text(
            "using S32 = int;\nnamespace Module { struct Value {}; }\n"
            "struct Query { const int* pointer() const & noexcept; "
            "int value() const noexcept(true); bool operator==(const Query&) const; };\n"
            "template<class T> int count(T value) noexcept(noexcept(value.size()));\n"
            "extern \"C\" int native(int);\n"
            "Module::Value make() { return {}; }\n",
            encoding="utf-8",
        )
        run(formatter, results)
        expanded = results.read_text(encoding="utf-8")
        assert "auto pointer() const& noexcept -> const S32*;" in expanded, expanded
        assert "auto value() const noexcept(true) -> S32;" in expanded, expanded
        assert "auto operator==(const Query&) const -> bool;" in expanded, expanded
        assert "auto count(T value) noexcept(noexcept(value.size())) -> S32;" in expanded, expanded
        assert 'extern "C" S32 native(S32);' in expanded, expanded
        assert "auto make() -> Module::Value" in expanded, expanded
        run(formatter, results, "--check")

        heavy = root / "heavy.hpp"
        heavy.write_text("struct Heavy {\n" + "".join(f"int field_{index};\n" for index in range(6000)) + "};\n", encoding="utf-8")
        wrapper = root / "wrapper.hpp"
        wrapper.write_text('#include "heavy.hpp"\nstruct Wrapper {};\n', encoding="utf-8")
        diagnostic = run(formatter, wrapper, "--dry-run", "--header-budget-ms", "1", expected=1)
        assert "header parsing took" in diagnostic and "transitive headers" in diagnostic, diagnostic
        implementation = root / "implementation.cpp"
        implementation.write_text('#include "heavy.hpp"\n', encoding="utf-8")
        run(formatter, implementation, "--header-budget-ms", "1")
        run(formatter, implementation, "--check", "--header-budget-ms", "1")
        result = subprocess.run([str(formatter), "--no_comment_checks", str(wrapper), "--", "-std=c++23", "-include-pch", "missing.pch"], capture_output=True, text=True)
        assert result.returncode == 2 and "Header timing requires source includes" in result.stderr, result.stdout + result.stderr

        result = subprocess.run([str(formatter), "--no_comment_checks", str(wrapper), "--", "--driver-mode=cl", "/std:c++latest", "/TP", "/Yumissing.hpp", "/Fpmissing.pch"], capture_output=True, text=True)
        assert result.returncode == 0, result.stdout + result.stderr

        paragraphs = root / "paragraphs.cpp"
        paragraphs.write_text(
            "auto input_size() -> int; auto allocate(int) -> int;\n"
            "auto read(int) -> void; auto record(int) -> void;\n"
            "auto process(int) -> void; bool ready;\n"
            "auto my_func() -> void {\n"
            "  auto size = input_size();\n"
            "  auto buffer = allocate(size);\n"
            "  read(buffer);\n"
            "  record(size);\n"
            "  if (ready) {\n"
            "    process(buffer);\n"
            "  }\n"
            "  if (!ready) {\n"
            "    process(buffer);\n"
            "    auto buffer = allocate(size);\n"
            "  }\n"
            "  auto other_size = input_size();\n"
            "  // A comment!\n"
            "  // The comment continues.\n"
            "  auto other_buffer = allocate(other_size);\n"
            "  if (true) {\n"
            "    process(other_buffer);\n"
            "    return;\n"
            "  }\n"
            "}\n",
            encoding="utf-8",
        )
        run(formatter, paragraphs)
        expanded = paragraphs.read_text(encoding="utf-8")
        expected_body = (
            "auto my_func() -> void {\n"
            "  auto size = input_size();\n"
            "  auto buffer = allocate(size);\n"
            "  read(buffer);\n"
            "  record(size);\n"
            "  if (ready) {\n"
            "    process(buffer);\n"
            "  }\n\n"
            "  if (!ready) {\n"
            "    process(buffer);\n\n"
            "    auto buffer = allocate(size);\n"
            "  }\n\n"
            "  auto other_size = input_size();\n\n"
            "  // A comment! The comment continues.\n"
            "  auto other_buffer = allocate(other_size);\n"
            "  if (true) {\n"
            "    process(other_buffer);\n"
            "    return;\n"
            "  }\n"
            "}\n"
        )
        assert expected_body in expanded, expanded
        run(formatter, paragraphs, "--check")

        opening = root / "opening_comments.cpp"
        opening.write_text(
            "void action();\n"
            "#define WRAP() do { \\\n /* Macro comment. */ \\\n action(); \\\n } while (false)\n"
            "namespace Example {\n\n// Namespace context.\nstruct Holder {\n\n"
            "// Member context.\nint value;\n};\n}\n"
            'const char* literal = R"tag({\n\n// Literal content.\n})tag";\n'
            "auto use(bool ready) -> void {\n\n// Body context.\n"
            "if (ready) {\n// First branch.\naction();\n} else {\n\n"
            "/* Second branch. */\naction();\n}\n"
            "for (int index = 0; index < 1; ++index) {\n\n// Loop context.\naction();\n}\n"
            "const auto callback = [] {\n\n// Lambda context.\naction();\n};\n"
            "callback();\n// Later context.\naction();\n"
            "if (ready)\n// Added braces.\naction();\nWRAP();\n}\n",
            encoding="utf-8",
        )
        run(formatter, opening)
        expanded = opening.read_text(encoding="utf-8")
        for expected in (
            "namespace Example {\n// Namespace context.",
            "struct Holder {\n  // Member context.",
            "auto use(bool ready) -> void {\n  // Body context.",
            "if (ready) {\n    // First branch.",
            "} else {\n    /* Second branch. */",
            "++index) {\n    // Loop context.",
            "callback = [] {\n    // Lambda context.",
            "callback();\n\n  // Later context.",
            "if (ready) {\n    // Added braces.",
            'R"tag({\n\n// Literal content.\n})tag"',
            "/* Macro comment. */",
        ):
            assert expected in expanded, expanded
        run(formatter, opening, "--check")
        assert opening.read_text(encoding="utf-8") == expanded

        scale = root / "opening_scale.cpp"
        scale.write_text(
            "void action();\nauto many() -> void {\n"
            + "if (true) {\n\n// Entry context.\naction();\n}\n" * 256
            + "}\n",
            encoding="utf-8",
        )
        run(formatter, scale)
        expanded = scale.read_text(encoding="utf-8")
        assert expanded.count("if (true) {\n    // Entry context.") == 256
        run(formatter, scale, "--check")
        assert scale.read_text(encoding="utf-8") == expanded

        constructor = root / "constructor.cpp"
        constructor.write_text(
            "struct Value { struct { int count; } data; "
            "Value() : data{1} {} "
            "Value(int count) : data{count} { data.count += 1; } };\n",
            encoding="utf-8",
        )
        run(formatter, constructor)
        expanded = constructor.read_text(encoding="utf-8")
        assert "} data;" in expanded, expanded
        assert "data(1) {}" in expanded, expanded
        assert "data(count) {" in expanded, expanded
        run(formatter, constructor, "--check")

        objects = root / "objects.cpp"
        objects.write_text(
            "struct Value { Value(int, int); };\n"
            "struct Record { int value; };\n"
            "struct Owner { Record member; Owner() : member{1} {} };\n"
            "void use() { Value object{1, 2}; Record record{3}; "
            "int array[] = {1, 2}; Record literal = {.value = 1}; "
            "(void)object; (void)record; (void)array; (void)literal; }\n",
            encoding="utf-8",
        )
        run(formatter, objects)
        expanded = objects.read_text(encoding="utf-8")
        assert "Value object(1, 2);" in expanded, expanded
        assert "Record record(3);" in expanded and "member(1)" in expanded, expanded
        assert "{1, 2}" in expanded and "{.value = 1}" in expanded, expanded
        run(formatter, objects, "--check")

        members = root / "members.cpp"
        members.write_text(
            "using S32 = int; struct Value { Value(); Value(int); }; "
            "struct Owner { int count{1}; Value member{}; int* pointer{}; }; "
            "void use() { Value value{}; int count{}; int* pointer{}; "
            "(void)value; (void)count; (void)pointer; }\n",
            encoding="utf-8",
        )
        run(formatter, members)
        expanded = members.read_text(encoding="utf-8")
        assert "S32 count = S32(1);" in expanded, expanded
        assert "Value member = Value();" in expanded, expanded
        assert "Value value = Value();" in expanded, expanded
        assert "S32 count = S32();" in expanded, expanded
        assert "S32* pointer = nullptr;" in expanded, expanded
        run(formatter, members, "--check")

        continuations = root / "continuations.cpp"
        continuations.write_text(
            "void action();\n"
            "#define KEEP() do { action(); } while (false)\n"
            "void use(bool ready) {\n"
            "  if (ready) { action(); } else { action(); } // Keep this here.\n"
            "  action();\n"
            "  do { action(); } while (ready);\n"
            "  action();\n"
            "  try { action(); } catch (...) { action(); }\n"
            "  action();\n"
            "  const auto callback = [] { action(); };\n"
            "  callback();\n"
            "  // One comment.\n"
            "  // Another line.\n"
            "  action(); // Attached to the call.\n"
            "}\n",
            encoding="utf-8",
        )
        run(formatter, continuations)
        expanded = continuations.read_text(encoding="utf-8")
        assert "} else {" in expanded, expanded
        assert "} while (ready);\n\n  action();" in expanded, expanded
        assert "} catch (...) {" in expanded, expanded
        assert "} // Keep this here." in expanded or "}  // Keep this here." in expanded, expanded
        assert "};\n\n  callback();" in expanded, expanded
        assert "callback();\n\n  // One comment. Another line.\n  action();" in expanded, expanded
        assert "#define KEEP()" in expanded, expanded
        run(formatter, continuations, "--check")

        directives = root / "directives.cpp"
        directives.write_text(
            "#ifndef EXAMPLE_H\n#define EXAMPLE_H\n"
            "#define FIRST 1\n#define SECOND 2\n"
            "#define STEP(value) \\\n  ((value) + 1)\n"
            "#define TOUCH(value) \\\n  do { \\\n    (value) += 1; \\\n  } while (false)\n"
            "#if FIRST\nint first;\n#elif SECOND\nint second;\n"
            "#else\nint other;\n#endif\n"
            "static_assert(STEP(2) == 3);\n"
            "void use() { int value = 0; TOUCH(value); }\n#endif\n",
            encoding="utf-8",
        )
        run(formatter, directives)
        expanded = directives.read_text(encoding="utf-8")
        assert "#ifndef EXAMPLE_H\n#define EXAMPLE_H\n#define FIRST 1\n#define SECOND 2" in expanded, expanded
        assert "#if FIRST\n\nint first;\n\n#elif SECOND\n\nint second;" in expanded, expanded
        assert "#else\n\nint other;\n\n#endif\n\nstatic_assert" in expanded, expanded
        assert "#define STEP(value) ((value) + 1)" in expanded, expanded
        assert "#define TOUCH(value)" in expanded and "\\\n" in expanded, expanded
        run(formatter, directives, "--check")

        inactive = root / "inactive.cpp"
        inactive.write_text(
            '#if 0\n#ifdef INNER\nint dormant;\n#endif\n#endif\n'
            'const char* text = R"text(\n#ifdef LITERAL\n#endif\n)text";\n',
            encoding="utf-8",
        )
        run(formatter, inactive)
        expanded = inactive.read_text(encoding="utf-8")
        assert "#if 0\n\n#ifdef INNER\n\nint dormant;\n\n#endif\n\n#endif" in expanded, expanded
        assert 'R"text(\n#ifdef LITERAL\n#endif\n)text"' in expanded, expanded
        run(formatter, inactive, "--check")

        comments = root / "comment_width.cpp"
        prose = "// " + " ".join(["readable"] * 10)
        declaration = "auto store_readable_qualified_names(const char* source, unsigned long long count) -> void {}"
        assert 80 < len(prose) <= 100
        assert 80 < len(declaration) <= 100
        comments.write_text(prose + "\n" + declaration + "\n", encoding="utf-8")
        run(formatter, comments)
        expanded = comments.read_text(encoding="utf-8")
        assert prose in expanded, expanded
        assert declaration in expanded, expanded
        run(formatter, comments, "--check")

        reflow = root / "comment_paragraphs.cpp"
        reflow.write_text(
            "// This paragraph starts on one line\n"
            "// and its continuation fits on that same line.\n"
            "//\n"
            "// - An item wraps within the configured width and its continuation needs to "
            "keep the indentation used by the original list item.\n"
            "//   - A nested item also needs enough text to wrap so its hanging indentation "
            "can be compared to the indentation of the outer bullet.\n"
            "// 2. A numbered item has enough text to wrap and the continuation follows the "
            "width of the item marker once it breaks across lines.\n"
            "//\n"
            "// ```cpp\n"
            "// auto value = example();\n"
            "// use(value);\n"
            "// ```\n"
            "//\n"
            "// clang-format off: keep the example's authored spacing\n"
            "// Keep  this line.\n"
            "// Keep  this other line.\n"
            "// clang-format on: the example ends here\n"
            "//\n"
            "static_assert(true); /* clang-format off */\n"
            "// Also keep  this line.\n"
            "// And this  separate line.\n"
            "/* clang-format on */\n"
            "//\n"
            "//   Input       Result\n"
            "//   Complex     100 MB/s\n"
            "static_assert(true);\n",
            encoding="utf-8",
        )
        run(formatter, reflow)
        expanded = reflow.read_text(encoding="utf-8")
        assert "// This paragraph starts on one line and its continuation fits on that same line.\n//\n" in expanded, expanded
        assert re.search(r"(?m)^// - .+\n//   \S", expanded), expanded
        assert re.search(r"(?m)^//   - .+\n//     \S", expanded), expanded
        assert re.search(r"(?m)^// 2\. .+\n//    \S", expanded), expanded
        assert "// ```cpp\n// auto value = example();\n// use(value);\n// ```" in expanded, expanded
        assert "// Keep  this line.\n// Keep  this other line." in expanded, expanded
        assert "// Also keep  this line.\n// And this  separate line." in expanded, expanded
        assert "//   Input       Result\n//   Complex     100 MB/s" in expanded, expanded
        run(formatter, reflow)
        assert reflow.read_text(encoding="utf-8") == expanded

        crlf_style = root / "crlf.clang-format"
        shared_style = Path("source/bazel/rules/.clang-format")
        crlf_style.write_text(
            shared_style.read_text(encoding="utf-8")
            .replace("ColumnLimit: 100", "ColumnLimit: 60")
            .replace("LineEnding: LF", "LineEnding: CRLF"),
            encoding="utf-8",
        )
        crlf = root / "comment_crlf.cpp"
        crlf.write_bytes(
            b"auto work() -> void {\r\n\r\n"
            b"  // This paragraph is long enough\r\n"
            b"  // to need wrapping after the formatter joins its lines.\r\n"
            b"  static_assert(true);\r\n}\r\n"
        )
        run(formatter, crlf, "--style", str(crlf_style))
        formatted = crlf.read_bytes()
        assert b"\n" not in formatted.replace(b"\r\n", b""), formatted
        assert (
            b"{\r\n  // This paragraph is long enough to need wrapping after"
            b"\r\n  // the formatter joins its lines." in formatted
        ), formatted
        run(formatter, crlf, "--style", str(crlf_style))
        assert crlf.read_bytes() == formatted

        source = root / "alias.cpp"
        source.write_text(
            "namespace Module { struct Value {}; }\n"
            "void use() { using Alias = ::Module::Value; "
            "{ int Alias = 0; (void)Alias; } "
            "Alias value; (void)value; }\n",
            encoding="utf-8",
        )
        run(formatter, source)
        output = source.read_text(encoding="utf-8")
        assert output.startswith(
            "// Tetrodotoxin Project\n"
            "// Copyright (c) 2023-present Matt Kaes and contributors\n"
        ), output
        assert "using Alias" not in output, output
        assert "::Module::Value value;" in output, output
        assert "int Alias = 0;" in output, output
        run(formatter, source, "--check")
        assert source.read_text(encoding="utf-8") == output

        expression = root / "expression.cpp"
        expression.write_text(
            "namespace Module { struct Value {}; }\n"
            "void use() { using Alias = ::Module::Value; "
            "auto value = Alias(); (void)value; }\n",
            encoding="utf-8",
        )
        run(formatter, expression)
        expanded = expression.read_text(encoding="utf-8")
        assert "using Alias" not in expanded, expanded
        assert "::Module::Value()" in expanded, expanded

        relative = root / "relative.cpp"
        relative.write_text(
            "namespace Module { struct Value {}; }\n"
            "void use() { using Alias = Module::Value; Alias value; "
            "(void)value; }\n",
            encoding="utf-8",
        )
        run(formatter, relative)
        expanded = relative.read_text(encoding="utf-8")
        assert "using Alias" not in expanded, expanded
        assert "::Module::Value value;" in expanded, expanded

        types = root / "types.hpp"
        types.write_text("namespace Module { struct Record {}; struct Other {}; }\n", encoding="utf-8")
        destructor = root / "destructor.cpp"
        destructor.write_text(
            '#include "types.hpp"\nvoid destroy(Module::Record& value) { '
            'using Alias = Module::Record; value.~Alias(); }\n', encoding="utf-8")
        run(formatter, destructor)
        expanded = destructor.read_text(encoding="utf-8")
        assert "using Alias" not in expanded and "value.~Record()" in expanded, expanded
        run(formatter, destructor, "--check")
        conditional = root / "conditional_alias.cpp"
        conditional.write_text(
            '#include "types.hpp"\n#if defined(SELECTED)\nusing Native = Module::Record;\n'
            '#else\nusing Native = Module::Other;\n#endif\nNative value;\n', encoding="utf-8")
        diagnostic = run(formatter, conditional, expected=1)
        assert "alias crosses a preprocessor branch" in diagnostic, diagnostic
        expanded = conditional.read_text(encoding="utf-8")
        assert expanded.count("using Native") == 2 and "Native value" in expanded, expanded
        run(formatter, conditional, "--check", expected=1)
        selected = subprocess.run(
            [str(formatter), "--no_comment_checks", str(conditional), "--", "-std=c++23", "-DSELECTED"],
            capture_output=True, text=True, encoding="utf-8")
        assert selected.returncode == 1 and "alias crosses a preprocessor branch" in selected.stderr, selected
        assert conditional.read_text(encoding="utf-8") == expanded
        local = root / "conditional_local.cpp"
        local.write_text(
            '#include "types.hpp"\n#if 1\nusing Native = Module::Record;\n'
            'Native value;\n#endif\n', encoding="utf-8")
        run(formatter, local)
        assert "using Native" not in local.read_text(encoding="utf-8")
        run(formatter, local, "--check")

        initializer = root / "initializer.cpp"
        initializer.write_text(
            "struct Value { explicit Value(int); };\n"
            "void use() { int scalar{42}; Value object{42}; "
            "(void)scalar; (void)object; }\n",
            encoding="utf-8",
        )
        run(formatter, initializer)
        expanded = initializer.read_text(encoding="utf-8")
        assert "int scalar(42);" in expanded, expanded
        assert "Value object(42);" in expanded, expanded

        allowed = root / "queries.cpp"
        allowed.write_text(
            "struct Query { bool ready() const; bool change(); "
            "bool inspect(const int*) const; "
            "bool read(const int&) const; "
            "const int* safe_pointer() const; };\n"
            "consteval bool always() { return true; }\n"
            "template<class T> void check() { "
            "if constexpr (always() && true) {} }\n"
            "void use(Query& query, const int* value, bool ready) { "
            "if (query.ready() && ready) {} "
            "if (query.inspect(value) && ready) {} "
            "if (query.read(*value) && ready) {} "
            "if (query.safe_pointer() && ready) {} "
            "if (query.change()) {} }\n",
            encoding="utf-8",
        )
        run(formatter, allowed)
        run(formatter, allowed, "--check")

        callback = root / "callback.cpp"
        callback.write_text(
            "void invoke(bool (*callback)());\n"
            "void use() { const auto named = [] { return true; }; "
            "invoke(named); invoke([] { return true; }); }\n",
            encoding="utf-8",
        )
        run(formatter, callback)
        expanded = callback.read_text(encoding="utf-8")
        assert "auto callback = []" in expanded, expanded
        assert "invoke(callback);" in expanded, expanded
        run(formatter, callback, "--check")

        nested = root / "nested_callbacks.cpp"
        nested.write_text(
            "void invoke(bool (*callback)());\n"
            "void use() { "
            "const auto named = [] { invoke([] { return true; }); }; "
            "invoke([] { const auto local = [] { return true; }; "
            "return local(); }); "
            "named(); }\n",
            encoding="utf-8",
        )
        run(formatter, nested)
        expanded = nested.read_text(encoding="utf-8")
        assert expanded.count("auto callback = []") == 2, expanded
        run(formatter, nested, "--check")

        returned = root / "returned_callback.cpp"
        returned.write_text(
            "auto callback() { return [] { return true; }; }\n",
            encoding="utf-8",
        )
        run(formatter, returned)
        expanded = returned.read_text(encoding="utf-8")
        assert "auto callback = []" in expanded, expanded
        assert "return callback;" in expanded, expanded
        run(formatter, returned, "--check")

        parameter = root / "parameter_callback.cpp"
        parameter.write_text(
            "void visit(bool (*visitor)());\n"
            "void use() { visit([] { return true; }); }\n",
            encoding="utf-8",
        )
        run(formatter, parameter)
        expanded = parameter.read_text(encoding="utf-8")
        assert "auto visitor = []" in expanded, expanded
        assert "visit(visitor);" in expanded, expanded
        run(formatter, parameter, "--check")

        constructor_callback = root / "constructor_callback.cpp"
        constructor_callback.write_text(
            "struct Bytes { explicit Bytes(int (*generator)(int)); };\n"
            "template<class T> struct Range { "
            "template<class F> explicit Range(F generator) {} };\n"
            "void use() { Bytes bytes([](int index) { return index; }); }\n"
            "void generic() { Range<int> range([](int value) { return value; }); }\n",
            encoding="utf-8",
        )
        run(formatter, constructor_callback)
        expanded = constructor_callback.read_text(encoding="utf-8")
        assert expanded.count("auto generator = []") == 2, expanded
        assert "Bytes bytes(generator);" in expanded, expanded
        assert "Range<int> range(generator);" in expanded, expanded
        run(formatter, constructor_callback, "--check")

        dependent_callback = root / "dependent_callback.cpp"
        dependent_callback.write_text(
            "struct Value { template<class F> void visit(F visitor) { visitor(); } };\n"
            "template<class T> void use(T& value) { value.visit([] {}); }\n"
            "void instantiate(Value& value) { use(value); }\n",
            encoding="utf-8",
        )
        run(formatter, dependent_callback)
        expanded = dependent_callback.read_text(encoding="utf-8")
        assert expanded.count("auto visitor = []") == 1, expanded
        assert "value.visit(visitor);" in expanded, expanded
        run(formatter, dependent_callback, "--check")

        constant_callback = root / "constant_callback.cpp"
        constant_callback.write_text(
            "static_assert([] { return true; }());\n",
            encoding="utf-8",
        )
        run(formatter, constant_callback)
        expanded = constant_callback.read_text(encoding="utf-8")
        assert "constexpr auto callback = []" in expanded, expanded
        assert "static_assert(callback());" in expanded, expanded
        run(formatter, constant_callback, "--check")

        fallback = root / "fallback_callback.cpp"
        fallback.write_text(
            "void visit(bool (*)());\n"
            "void use() { int callback = 0; (void)callback; "
            "visit([] { return true; }); }\n",
            encoding="utf-8",
        )
        run(formatter, fallback)
        expanded = fallback.read_text(encoding="utf-8")
        assert "int callback = 0;" in expanded, expanded
        assert "auto callback = []" in expanded, expanded
        assert "visit(callback);" in expanded, expanded

        moved = root / "moved_callbacks.cpp"
        moved.write_text(
            "template<class F> void invoke(F callback) { callback(); }\n"
            "void both(bool (*first)(), bool (*second)());\n"
            "void use() { invoke([] { invoke([] { return true; }); }); "
            "both([] { return true; }, [] { return false; }); }\n",
            encoding="utf-8",
        )
        run(formatter, moved)
        expanded = moved.read_text(encoding="utf-8")
        assert expanded.count("auto callback = []") == 2, expanded
        assert "auto first = []" in expanded, expanded
        assert "auto second = []" in expanded, expanded
        assert "both(first, second);" in expanded, expanded
        run(formatter, moved, "--check")

        instantiated = root / "instantiated_callback.cpp"
        instantiated.write_text(
            "template<class T> auto value(T source) { "
            "return [source] { return source; }(); }\n"
            "void use() { (void)value(1); (void)value(2L); }\n",
            encoding="utf-8",
        )
        run(formatter, instantiated)
        expanded = instantiated.read_text(encoding="utf-8")
        assert expanded.count("auto callback = [source]") == 1, expanded
        assert "auto callback = callback;" not in expanded, expanded
        run(formatter, instantiated, "--check")

        writable = root / "writable.cpp"
        original = (
            "namespace Access { struct Bytes {}; }\n"
            "struct Query { bool change(); bool write(int*) const; "
            "bool change_ref(int&) const; bool consume(Access::Bytes) const; "
            "int* pointer() const; };\n"
            "bool global();\n"
            "void use(Query& query, int* value, Access::Bytes access, "
            "bool ready, int counter) {\n"
            "if (query.change() && ready) {}\n"
            "if (query.write(value) && ready) {}\n"
            "if (query.change_ref(*value) && ready) {}\n"
            "if (query.consume(access) && ready) {}\n"
            "if (query.pointer() && ready) {}\n"
            "if (global() && ready) {}\n"
            "if ((ready = true)) {}\n"
            "if (++counter) {}\n"
            "}\n"
        )
        writable.write_text(original, encoding="utf-8")
        diagnostic = run(formatter, writable, "--dry-run", expected=1)
        assert diagnostic.count("compound if condition uses") == 6, diagnostic
        assert diagnostic.count("move assignments and increments") == 2, diagnostic
        assert writable.read_text(encoding="utf-8") == original

        repeated = root / "instantiated_condition.cpp"
        repeated.write_text(
            "struct Query { bool change(); };\n"
            "template<class T> void check(Query& query, T ready) { "
            "if (query.change() && ready) {} }\n"
            "void use(Query& query) { check(query, true); check(query, 1); }\n",
            encoding="utf-8",
        )
        diagnostic = run(formatter, repeated, "--dry-run", expected=1)
        assert diagnostic.count("compound if condition uses") == 1, diagnostic

        overloaded = root / "overloaded_condition.cpp"
        overloaded.write_text(
            "struct Flag { Flag& operator=(const Flag&); "
            "Flag& operator++(); explicit operator bool() const; };\n"
            "void use(Flag& state, const Flag& next) { "
            "if ((state = next)) {} if (++state) {} }\n",
            encoding="utf-8",
        )
        diagnostic = run(formatter, overloaded, "--dry-run", expected=1)
        assert diagnostic.count("move assignments and increments") == 2, diagnostic

        numeric = root / "numeric.cpp"
        numeric.write_text(
            "namespace std { using uint32_t = unsigned int; }\n"
            "using U32 = unsigned int;\n"
            "template<class T> struct Box {};\n"
            "void use() { std::uint32_t value = 1; "
            "Box<std::uint32_t> box; (void)value; (void)box; }\n",
            encoding="utf-8",
        )
        run(formatter, numeric)
        expanded = numeric.read_text(encoding="utf-8")
        assert "U32 value = 1;" in expanded, expanded
        assert "Box<U32> box;" in expanded, expanded
        assert "using uint32_t = unsigned int;" in expanded, expanded
        run(formatter, numeric, "--check")

        typedef = root / "typedef.cpp"
        typedef.write_text(
            "using uint32_t = unsigned int;\n"
            "typedef uint32_t U32;\n"
            "void use() { uint32_t value = 1; (void)value; }\n",
            encoding="utf-8",
        )
        run(formatter, typedef)
        expanded = typedef.read_text(encoding="utf-8")
        assert "typedef uint32_t U32;" in expanded, expanded
        assert "U32 value = 1;" in expanded, expanded

        mismatched = root / "mismatched.cpp"
        mismatched.write_text(
            "using uint32_t = unsigned long long;\n"
            "using U32 = unsigned int;\n"
            "void use() { uint32_t value = 1; (void)value; }\n",
            encoding="utf-8",
        )
        run(formatter, mismatched)
        assert "uint32_t value = 1;" in mismatched.read_text(
            encoding="utf-8"
        )

        distinct = root / "distinct.cpp"
        distinct.write_text(
            "using uint32_t = unsigned long;\n"
            "using U32 = unsigned int;\n"
            "void use() { uint32_t value = 1; (void)value; }\n",
            encoding="utf-8",
        )
        run(formatter, distinct, compiler=["--target=x86_64-pc-windows-msvc"])
        assert "U32 value = 1;" in distinct.read_text(
            encoding="utf-8"
        )

        builtins = root / "builtins.cpp"
        builtins.write_text(
            "using S8 = signed char; using S16 = signed short; "
            "using S32 = signed int; using S64 = signed long long;\n"
            "using U8 = unsigned char; using U16 = unsigned short; "
            "using U32 = unsigned int; using U64 = unsigned long long;\n"
            "using R32 = float; using R64 = double;\n"
            "template<class T> struct Box {};\n"
            "int use(unsigned int count, long offset) { "
            "short small = 1; unsigned char byte = 1; "
            "unsigned long length = 1; float ratio = 1; "
            "double total = 1; Box<long> box; "
            "signed delta = -1; unsigned flags = 1; "
            "long long wide = 1; unsigned short narrow = 1; "
            "char text = 'x'; bool ready = true; "
            "(void)small; (void)byte; (void)length; (void)ratio; "
            "(void)total; (void)box; (void)delta; (void)flags; "
            "(void)wide; (void)narrow; (void)text; (void)ready; "
            "return count + offset; }\n",
            encoding="utf-8",
        )
        run(formatter, builtins)
        expanded = builtins.read_text(encoding="utf-8")
        assert "auto use(U32 count, S64 offset) -> S32" in expanded, expanded
        assert "S16 small" in expanded, expanded
        assert "U8 byte" in expanded, expanded
        assert "U64 length" in expanded, expanded
        assert "R32 ratio" in expanded, expanded
        assert "R64 total" in expanded, expanded
        assert "Box<S64> box" in expanded, expanded
        assert "S32 delta" in expanded, expanded
        assert "U32 flags" in expanded, expanded
        assert "S64 wide" in expanded, expanded
        assert "U16 narrow" in expanded, expanded
        assert "char text" in expanded, expanded
        assert "bool ready" in expanded, expanded
        assert "using S32 = signed int;" in expanded, expanded
        run(formatter, builtins, "--check")

        (root / "TETRO.project").write_text('{"name":"toolchain"}', encoding="utf-8")
        scalar_owner = root / "source/toolchain/toolchain.hpp"
        scalar_owner.parent.mkdir(parents=True)
        scalar_owner.write_text(
            "#pragma once\n\n#define TOOLCHAIN_PRIVATE_HEADER 1\n"
            "using S32 = int;\nint count;\n",
            encoding="utf-8",
        )
        run(formatter, scalar_owner)
        assert "int count;" in scalar_owner.read_text(encoding="utf-8")

        unavailable = root / "unavailable.cpp"
        unavailable.write_text(
            "using uint16_t = unsigned short;\n"
            "void use() { uint16_t value = 1; (void)value; }\n",
            encoding="utf-8",
        )
        diagnostic = run(formatter, unavailable, expected=1)
        assert "noncanonical numeric type requires U16" in diagnostic, diagnostic
        assert "uint16_t value = 1;" in unavailable.read_text(
            encoding="utf-8"
        )
        (root / "TETRO.project").unlink()

        forbidden = root / "forbidden.cpp"
        forbidden.write_text(
            "using WCHAR = wchar_t;\n"
            "void use() { WCHAR alias = 0; wchar_t direct = 0; "
            "(void)alias; (void)direct; __builtin_unreachable(); }\n",
            encoding="utf-8",
        )
        diagnostic = run(formatter, forbidden, "--dry-run", expected=1)
        assert diagnostic.count("wchar_t and its aliases") == 3, diagnostic
        assert diagnostic.count("__builtin_unreachable is forbidden") == 1, diagnostic

        unsafe = root / "unsafe.cpp"
        unsafe.write_text(
            "namespace std { void unreachable(); }\n"
            "struct Forward; struct Forward {};\n"
            "struct State { mutable int count; };\n"
            "void use() { auto callback = []() mutable {}; "
            "auto text = L\"wide\"; auto character = L'x'; "
            "(void)callback; (void)text; (void)character; std::unreachable(); "
            "auto stop = std::unreachable; stop(); }\n",
            encoding="utf-8",
        )
        diagnostic = run(formatter, unsafe, "--dry-run", expected=1)
        assert diagnostic.count("wide literals are forbidden") == 2, diagnostic
        assert diagnostic.count("mutable is forbidden") == 2, diagnostic
        assert diagnostic.count("forward declarations are forbidden") == 1, diagnostic
        assert diagnostic.count("__builtin_unreachable is forbidden") == 2, diagnostic
        recursive = root / "recursive.cpp"
        recursive.write_text(
            "void use() { auto recurse = [](this auto&& self, int count) -> int { "
            "if (count == 0) { return 0; } return self(count - 1); }; "
            "(void)recurse(3); }\n", encoding="utf-8")
        run(formatter, recursive)
        run(formatter, recursive, "--check")

        assumption = root / "assumption.cpp"
        assumption.write_text("void use(bool ready) { __assume(ready); __assume(false); }\n", encoding="utf-8")
        result = subprocess.run([str(formatter), "--no_comment_checks", "--dry-run", str(assumption), "--", "-std=c++23", "-fms-extensions"], capture_output=True, text=True)
        assert result.returncode == 1 and result.stderr.count("__builtin_unreachable is forbidden") == 1, result.stdout + result.stderr

        memory = root / "memory.cpp"
        memory.write_text(
            "extern \"C\" void* memcpy(void*, const void*, __SIZE_TYPE__);\n"
            "extern \"C\" void* malloc(__SIZE_TYPE__);\n"
            "void use(void* output, const void* input) { auto copy = memcpy; "
            "copy(output, input, 1); auto block = malloc(1); "
            "int* value = new int(1); delete value; (void)block; }\n",
            encoding="utf-8",
        )
        diagnostic = run(formatter, memory, "--dry-run", expected=1)
        assert diagnostic.count("raw byte operations belong") == 1, diagnostic
        assert diagnostic.count("raw allocation belongs") == 3, diagnostic
        c_memory = root / "memory.c"
        c_memory.write_text('void* copy(void* output, const void* input) { return __builtin_memcpy(output, input, 1); }\n', encoding="utf-8")
        result = subprocess.run([str(formatter), "--no_comment_checks", "--dry-run", str(c_memory)], capture_output=True, text=True)
        assert result.returncode == 1 and "raw byte operations belong" in result.stderr, result.stdout + result.stderr
        includes = root / "includes.cpp"
        (root / "string.h").write_text("", encoding="utf-8")
        includes.write_text('#define BYTES "string.h"\n#include BYTES\n', encoding="utf-8")
        diagnostic = run(formatter, includes, "--dry-run", expected=1)
        assert "<string.h> is forbidden" in diagnostic, diagnostic
        owner = root / "owner"
        (owner / "source/perimortem/memory/allocator").mkdir(parents=True)
        (owner / "TETRO.project").write_text('{"name":"perimortem"}', encoding="utf-8")
        global_allocator = owner / "source/perimortem/memory/allocator/global.cpp"
        global_allocator.write_text('extern "C" void* malloc(__SIZE_TYPE__);\nvoid* allocate() { return malloc(1); }\n', encoding="utf-8")
        run(formatter, global_allocator)
        run(formatter, global_allocator, "--check")
        data = owner / "source/perimortem/core/data.h"
        data.parent.mkdir(parents=True)
        original = "// Unreviewed foundational change\n"
        data.write_text(original, encoding="utf-8")
        diagnostic = run(formatter, data, expected=1)
        assert "reviewed SHA-256" in diagnostic and data.read_text(encoding="utf-8") == original, diagnostic

        platform = root / "platform.hpp"
        platform.write_text(
            "using WCHAR = wchar_t;\n"
            "#define STOP() __builtin_unreachable()\n",
            encoding="utf-8",
        )
        boundary = root / "boundary.cpp"
        boundary.write_text(
            '#include "platform.hpp"\n'
            "void use(WCHAR* name) { (void)name; STOP(); }\n",
            encoding="utf-8",
        )
        diagnostic = run(formatter, boundary, "--dry-run", expected=1)
        assert diagnostic.count("wchar_t and its aliases") == 1, diagnostic
        assert diagnostic.count("__builtin_unreachable is forbidden") == 1, diagnostic

        text = root / "text.cpp"
        text.write_text(
            "void use() { char text[] = \"wchar_t __builtin_unreachable()\"; "
            "char16_t utf16[] = u\"text\"; (void)text; (void)utf16; }\n",
            encoding="utf-8",
        )
        run(formatter, text)
        run(formatter, text, "--check")

        aliases = root / "namespace_alias.cpp"
        aliases.write_text(
            "namespace Module { struct Value { using Associated = int; }; "
            "using Short = Value; typedef Short Other; }\n"
            "Module::Short first; Module::Other second; Module::Short::Associated child;\n"
            "struct Record { int field; }; typedef struct Owned { int count; } Owned;\n"
            "void use() { typedef Module::Value Local; Local value; (void)value; }\n",
            encoding="utf-8",
        )
        run(formatter, aliases)
        expanded = aliases.read_text(encoding="utf-8")
        assert "using Short" not in expanded and "typedef Short" not in expanded, expanded
        assert "typedef struct Owned" in expanded, expanded
        assert "using Associated = int;" in expanded, expanded
        assert "::Module::Value first;" in expanded and "::Module::Value second;" in expanded, expanded
        run(formatter, aliases, "--check")

        pointer = root / "pointer.cpp"
        original = (
            "namespace Module { struct Value {}; }\n"
            "void use() { using Ptr = ::Module::Value*; "
            "const Ptr ptr = nullptr; (void)ptr; }\n"
        )
        pointer.write_text(original, encoding="utf-8")
        diagnostic = run(formatter, pointer, "--dry-run", expected=1)
        assert "alias requires manual review" in diagnostic, diagnostic
        assert pointer.read_text(encoding="utf-8") == original

        member = root / "member.cpp"
        member.write_text(
            "namespace Module { struct Value {}; }\n"
            "struct Holder { using Item = ::Module::Value; };\n",
            encoding="utf-8",
        )
        run(formatter, member)
        assert "using Item = ::Module::Value;" in member.read_text(
            encoding="utf-8"
        )

        private = root / "private.hpp"
        private.write_text(
            "#pragma once\n\n#define TOOLCHAIN_PRIVATE_HEADER 1\n",
            encoding="utf-8",
        )
        first = subprocess.run(
            [str(formatter), "--no_comment_checks", str(private), "--", "-std=c++23", "-xc++-header"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert first.returncode == 0, first.stdout + first.stderr
        result = subprocess.run(
            [str(formatter), "--no_comment_checks", "--check", str(private), "--", "-std=c++23", "-xc++-header"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert result.returncode == 0, result.stdout + result.stderr

        public = root / "public.hpp"
        public.write_text(
            "#pragma once\n\n// #define TOOLCHAIN_PRIVATE_HEADER 1\n",
            encoding="utf-8",
        )
        diagnostic = run(
            formatter, public, "--dry-run", expected=1
        )
        assert "header must define one type family" in diagnostic

        unknown = root / "unknown.cpp"
        original = "// Copyright (c) 2024 Another Author\nvoid use() {}\n"
        unknown.write_text(original, encoding="utf-8")
        diagnostic = run(formatter, unknown, expected=1)
        assert "copyright header requires manual review" in diagnostic
        assert unknown.read_text(encoding="utf-8") == original


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
