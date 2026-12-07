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
        diagnostic = run(formatter, callback, "--dry-run", expected=1)
        assert diagnostic.count("assign lambda callbacks") == 1, diagnostic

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
        diagnostic = run(formatter, nested, "--dry-run", expected=1)
        assert diagnostic.count("assign lambda callbacks") == 2, diagnostic

        returned = root / "returned_callback.cpp"
        returned.write_text(
            "auto callback() { return [] { return true; }; }\n",
            encoding="utf-8",
        )
        diagnostic = run(formatter, returned, "--dry-run", expected=1)
        assert diagnostic.count("assign lambda callbacks") == 1, diagnostic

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
        run(formatter, distinct)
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
        assert "S32 use(U32 count, S64 offset)" in expanded, expanded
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
        run(formatter, unavailable)
        assert "uint16_t value = 1;" in unavailable.read_text(
            encoding="utf-8"
        )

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
