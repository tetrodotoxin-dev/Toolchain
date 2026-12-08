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
            "  // A comment!\n"
            "  // The comment continues.\n"
            "  auto other_buffer = allocate(other_size);\n"
            "  if (true) {\n"
            "    process(other_buffer);\n"
            "    return;\n"
            "  }\n"
            "}\n"
        )
        assert expected_body in expanded, expanded
        run(formatter, paragraphs, "--check")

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
        assert "data{1} {}" in expanded, expanded
        assert "data{count} {" in expanded, expanded
        run(formatter, constructor, "--check")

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
        assert "callback();\n\n  // One comment.\n  // Another line.\n  action();" in expanded, expanded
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
        declaration = "void store_readable_qualified_names(const char* source, unsigned long long count) {}"
        assert 80 < len(prose) <= 100
        assert 80 < len(declaration) <= 100
        comments.write_text(prose + "\n" + declaration + "\n", encoding="utf-8")
        run(formatter, comments)
        expanded = comments.read_text(encoding="utf-8")
        assert prose in expanded, expanded
        assert declaration in expanded, expanded
        run(formatter, comments, "--check")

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
