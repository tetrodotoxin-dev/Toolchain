# Copyright (c) 2023-present Matt Kaes and contributors

"""Exercise native source rewrites and diagnostics on independent files."""

from pathlib import Path
import subprocess
import sys
import tempfile


def run(formatter, path, *options, expected=0):
    result = subprocess.run(
        [str(formatter), *options, str(path), "--", "-std=c++23", "-xc++"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == expected, result.stdout + result.stderr
    return result.stdout + result.stderr


def main(formatter):
    with tempfile.TemporaryDirectory(prefix="tetro-native-format-") as temporary:
        root = Path(temporary)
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
        assert "Value object{42};" in expanded, expanded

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
            [str(formatter), str(private), "--", "-std=c++23", "-xc++-header"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert first.returncode == 0, first.stdout + first.stderr
        result = subprocess.run(
            [str(formatter), "--check", str(private), "--", "-std=c++23", "-xc++-header"],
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
        assert "header must define one top-level class" in diagnostic

        unknown = root / "unknown.cpp"
        original = "// Copyright (c) 2024 Another Author\nvoid use() {}\n"
        unknown.write_text(original, encoding="utf-8")
        diagnostic = run(formatter, unknown, expected=1)
        assert "copyright header requires manual review" in diagnostic
        assert unknown.read_text(encoding="utf-8") == original


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
