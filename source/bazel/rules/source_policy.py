# Copyright (c) 2023-present Matt Kaes and contributors

"""Validate C and C++ structure that clang-format leaves semantic."""

from functools import cached_property
import hashlib
import re

HEADERS = {".h", ".hpp"}
IMPLEMENTATIONS = {".cpp"}
PROJECT_HEADER = (
    "// Tetrodotoxin Project\n"
    "// Copyright (c) 2023-present Matt Kaes and contributors\n"
)
COPYRIGHT_LINE = "// Copyright (c) 2023-present Matt Kaes and contributors"


def canonicalize_header(source):
    """Use the shared project notice while preserving any other copyright."""
    if source.startswith(PROJECT_HEADER):
        return source

    lines = source.splitlines(keepends=True)
    first = lines[0].rstrip("\r\n") if lines else ""
    second = lines[1].rstrip("\r\n") if len(lines) > 1 else ""
    if first == "// Tetrodotoxin Project" and second == COPYRIGHT_LINE:
        return PROJECT_HEADER + "".join(lines[2:])

    if first == "// Tetrodotoxin Project" and second.startswith("// Copyright"):
        return source

    if first == "// Tetrodotoxin Project":
        return PROJECT_HEADER + "".join(lines[1:])

    if first.startswith("// # ") and second == COPYRIGHT_LINE:
        return PROJECT_HEADER + "".join(lines[2:])

    if first == COPYRIGHT_LINE:
        return PROJECT_HEADER + "".join(lines[1:])

    if first.startswith("// Copyright") or (
        first.startswith("// # ") and second.startswith("// Copyright")
    ):
        return source

    return PROJECT_HEADER + "\n" + source


def header_errors(path, source):
    if path.suffix not in HEADERS | IMPLEMENTATIONS | {".c"}:
        return []

    if source.startswith(PROJECT_HEADER):
        return []

    return [f"{path}:1: copyright header requires the Tetrodotoxin Project notice"]


class SourceAnalysis:
    """Own lexical positions and derived structure for one source text version."""

    def __init__(self, source):
        self.source = source

        self.wide_literals = []
        self.code, self.comments = lexical(source, self.wide_literals)

    @cached_property
    def raw_tokens(self):
        return [
            (match.group(0), match.start(), match.end())
            for match in TOKENS.finditer(self.code)
        ]

    @cached_property
    def tokens(self):
        lines = self.source.splitlines(keepends=True)
        logical_lines = [line.rstrip("\n") for line in lines]
        code_lines = self.code.splitlines()
        directives = []
        offset = 0
        for index, line in enumerate(lines):
            if directive(code_lines[index]):
                end = logical_end(logical_lines, index)
                length = sum(map(len, lines[index : end + 1]))
                directives.append((offset, offset + length))

            offset += len(line)

        tokens = []
        index = 0
        for token in self.raw_tokens:
            while index < len(directives) and token[1] >= directives[index][1]:
                index += 1

            if index == len(directives) or token[1] < directives[index][0]:
                tokens.append(token)

        return tokens

    @cached_property
    def delimiters(self):
        stacks = {opening: [] for opening in "({["}
        matched = {opening: {} for opening in stacks}
        closing = {")": "(", "}": "{", "]": "["}
        for index, (token, _, _) in enumerate(self.tokens):
            if token in stacks:
                stacks[token].append(index)
            elif token in closing and stacks[closing[token]]:
                opening = closing[token]
                start = stacks[opening].pop()
                matched[opening][start] = index
                matched[opening][index] = start

        return matched

    @cached_property
    def preprocessor(self):
        return preprocessor_violations(self.source, self.code)

    @cached_property
    def paragraphs(self):
        return paragraph_violations(self)

    @cached_property
    def multiline_braces(self):
        return multiline_brace_violations(self)


USING_NAMESPACE = re.compile(r"\busing\s+namespace\s+([^;]+);")
SELECTIVE_USING = re.compile(
    r"\busing\s+" r"((?:[A-Za-z_][A-Za-z0-9_]*\s*::\s*)+" r"[A-Za-z_][A-Za-z0-9_]*)\s*;"
)
MODULE_NAMESPACE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\s*::\s*[A-Za-z_][A-Za-z0-9_]*")
NAMESPACE_DECLARATION = re.compile(
    r"\b(?:inline\s+)?namespace"
    r"(?:\s+[A-Za-z_][A-Za-z0-9_]*(?:\s*::\s*[A-Za-z_][A-Za-z0-9_]*)*)?"
    r"\s*(?:\{|=)"
)
IMPLEMENTATION_TYPE_DEFINITION = re.compile(
    r"(?m)^[ \t]*(?:class|struct|union)\s+([A-Za-z_][A-Za-z0-9_]*)\b|"
    r"^[ \t]*enum\s+(?:class\s+|struct\s+)?([A-Za-z_][A-Za-z0-9_]*)\b"
)
OWNED_TYPE_DECLARATION = re.compile(
    r"\b(?:class|struct|union)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"\s*(?=final\b|[{:;<])|"
    r"\benum(?:\s+(?:class|struct))?\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"\s*(?=[:{;])"
)
RAW_STRING = re.compile(r'(?:u8|u|U|L)?R"([^ ()\\\t\r\n]{0,16})\(')
LEXICAL_BOUNDARY = re.compile(
    r"//|/\*|" + RAW_STRING.pattern + r"|(?<!\w)(?:u8|u|U|L)[\"']|[\"']"
)
FORWARD_DECLARATION = re.compile(
    r"\b(?:class|struct|union)\s+[A-Za-z_][A-Za-z0-9_]*\s*;|"
    r"\benum(?:\s+(?:class|struct))?\s+[A-Za-z_][A-Za-z0-9_]*"
    r"(?:\s*:\s*[^;{]+)?\s*;"
)
HEADER_NAMESPACE = re.compile(
    r"\bnamespace\s+([A-Za-z_][A-Za-z0-9_]*(?:::[A-Za-z_][A-Za-z0-9_]*)*)\s*\{"
)
CPP_CLASS = re.compile(r"(?m)^[ \t]*(?:class|enum\s+(?:class|struct))\s+[A-Za-z_]\w*\b")
CPLUSPLUS_TEST = re.compile(
    r"(!?)\s*(?:__cplusplus|defined\s*(?:\(\s*__cplusplus\s*\)|\s+__cplusplus))"
)
PLATFORM_CONDITION = re.compile(
    r"\b(?:PERI_(?:LINUX|WINDOWS|WASM|MACOS|FREEBSD)|"
    r"_WIN32|__linux__|__APPLE__|__EMSCRIPTEN__|__FreeBSD__)\b"
)
PLATFORM_INCLUDE = re.compile(
    r"^\s*#\s*include\s*[<\"](?:windowsx?\.h|unistd\.h|poll\.h|dlfcn\.h|"
    r"sys/|linux/|wayland|mach/|CoreFoundation/|emscripten(?:\.h|/))"
)
SYSTEM_INCLUDE = re.compile(r"^\s*#\s*include\s*<([^>]+)>")
PRIVATE_HEADER_MARKER = re.compile(
    r"(?m)^[ \t]*#[ \t]*define[ \t]+TOOLCHAIN_PRIVATE_HEADER" r"[ \t]+1[ \t]*$"
)
PRIVATE_HEADER_TOKEN = re.compile(r"\bTOOLCHAIN_PRIVATE_HEADER\b")
NAMED_CAST = re.compile(
    r"\b(?:const|dynamic|reinterpret|static)_cast\s*<|"
    r"\bstd\s*::\s*bit_cast\s*<|"
    r"\b__builtin_bit_cast\s*\("
)
STANDARD_INTEGER_INCLUDE = re.compile(
    r'^[ \t]*#[ \t]*include[ \t]*[<"](?:inttypes|stdint)\.h[>"]'
    r"[ \t]*(?://.*)?(?:\r?\n|$)",
    re.MULTILINE,
)
STANDARD_INTEGER_MACRO = re.compile(
    r"\b(?:"
    r"(?:PRI|SCN)[diouxX](?:8|16|32|64|LEAST(?:8|16|32|64)|"
    r"FAST(?:8|16|32|64)|MAX|PTR)|"
    r"(?:U?INT(?:8|16|32|64)|U?INT_(?:LEAST|FAST)(?:8|16|32|64)|"
    r"U?INTPTR|U?INTMAX|SIZE|PTRDIFF|SIG_ATOMIC|WCHAR|WINT)_"
    r"(?:MIN|MAX|C)"
    r")\b"
)
CONDITIONAL_DIRECTIVES = {
    "if",
    "ifdef",
    "ifndef",
    "elif",
    "elifdef",
    "elifndef",
    "else",
    "endif",
}
PREPROCESSOR_CONTENT = {
    "define",
    "error",
    "include",
    "pragma",
    "undef",
}
TOKENS = re.compile(
    r"<=>|<<=|>>=|->\*|::|->|&&|\|\||\+\+|--|<<|>>|"
    r"==|!=|<=|>=|\+=|-=|\*=|/=|%=|&=|\|=|\^=|"
    r"[A-Za-z_][A-Za-z0-9_]*|"
    r"[{}()\[\];<>=,*&:.?~!+\-/|%^]"
)
CONTROL = {"if", "for", "while", "switch", "do", "try", "else", "catch"}
STATEMENTS = {"break", "co_return", "continue", "delete", "goto", "return", "throw"}
DECLARATIONS = {
    "auto",
    "class",
    "const",
    "consteval",
    "constexpr",
    "constinit",
    "enum",
    "extern",
    "long",
    "register",
    "short",
    "signed",
    "static",
    "static_assert",
    "struct",
    "thread_local",
    "typedef",
    "union",
    "unsigned",
    "using",
    "volatile",
}
RAW_ALLOCATORS = {
    "VirtualAlloc",
    "VirtualFree",
    "HeapAlloc",
    "HeapFree",
    "MapViewOfFile",
    "UnmapViewOfFile",
    "aligned_alloc",
    "calloc",
    "free",
    "malloc",
    "mmap",
    "mremap",
    "munmap",
    "posix_memalign",
    "realloc",
}
RAW_MEMORY_OPERATIONS = {
    "memcpy",
    "memmove",
    "memset",
    "memcmp",
    "__builtin_memcpy",
    "__builtin_memmove",
    "__builtin_memset",
    "__builtin_memcmp",
}
# Toolchain owns exceptional source paths so each foundational capability is
# reviewed together with the policy that protects it.
APPROVED_RAW_ALLOCATION_FILES = {
    ("toolchain", "source/toolchain/compile/allocation.hpp"),
}
# TTX's retention fixture stays in C to exercise independently authored
# providers. Its malloc/free pair gives the provider control of storage through
# final release while keeping the fixture independent of C++ allocation APIs.
APPROVED_RAW_ALLOCATION_CALLS = {
    (
        "perimortem",
        "source/perimortem/memory/allocator/bibliotheca.cpp",
    ): {"aligned_alloc", "free", "VirtualAlloc", "VirtualFree", "mmap", "munmap"},
    ("perimortem", "source/perimortem/memory/allocator/global.cpp"): {
        "malloc",
        "free",
    },
    ("ttx", "validation/providers/retention/provider.c"): {"malloc", "free"},
}
APPROVED_PLACEMENT_NEW_FILES = {
    ("toolchain", "source/toolchain/memory/lifetime.hpp"),
}
# Lifetime's interoperability fixture includes the foreign declarations before
# and after its own header. Production sources retain the C header boundary.
APPROVED_CPP_HEADERS = {
    ("toolchain", "validation/integration/lifetime.cpp"): {"atomic", "new"},
    ("toolchain", "validation/integration/comment_patterns_native.cpp"): {
        "atomic", "barrier", "iostream", "string", "thread", "vector",
    },
}
# The native source tool consumes Clang's C++ API and STL. Keep that exception
# inside its own binary sources; runtime and SDK code retain the C header rule.
NATIVE_FORMATTER_PREFIX = "source/toolchain/format_native/"
# Perimortem Data owns C byte builtins and C++ named casts. Locking both headers
# makes new primitives require Toolchain policy review. Token pins allow normal
# formatting and comment edits without widening the builtin exception.
LOCKED_TOKEN_DIGESTS = {
    ("perimortem", "source/perimortem/core/data.h"): (
        "f7ff797bfa70acf71cdf33b35c15f982834c3f5af9a13b09efb2558c101b09d6"
    ),
    ("perimortem", "source/perimortem/core/data.hpp"): (
        "febc8d36f3278b7276f6f3e5efe75e1bc29faf74b6909230cb2680a01903e1e5"
    ),
}
APPROVED_FLEXIBLE_TYPE_FILES = {
    ("toolchain", "source/toolchain/toolchain.h"),
    ("toolchain", "source/toolchain/toolchain.hpp"),
}
APPROVED_RAW_MEMORY_CALLS = {
    ("perimortem", "source/perimortem/core/data.h"): {
        "__builtin_memcpy",
        "__builtin_memmove",
        "__builtin_memset",
        "__builtin_memcmp",
    },
}
# Layout keeps Clang's formatting type out of the native tool's public header.
APPROVED_OPAQUE_DECLARATIONS = {
    ("toolchain", "source/toolchain/format_native/layout.hpp"): {"struct Style;"},
}
# Clang offsets and PCRE2 byte pointers have reviewed conversions at their
# integration boundaries. Other casts still belong to Perimortem Data.
APPROVED_NATIVE_CASTS = {
    ("toolchain", "source/toolchain/format_native/layout.cpp"): {
        ("static_cast", "unsigned"),
    },
    ("toolchain", "source/toolchain/format_native/directives.cpp"): {
        ("static_cast", "unsigned"),
    },
    ("toolchain", "source/toolchain/format_native/comments/pattern.cpp"): {
        ("reinterpret_cast", "PCRE2_SPTR"),
    },
}
NATIVE_CAST_TARGET = re.compile(r"(static_cast|reinterpret_cast)\s*<\s*(\w+)\s*>")
APPROVED_STANDARD_INTEGER_FILES = set()
CANONICAL_TYPE_SUBSTITUTIONS = {
    "int8_t": "S8",
    "int16_t": "S16",
    "int32_t": "S32",
    "int64_t": "S64",
    "uint8_t": "U8",
    "uint16_t": "U16",
    "uint32_t": "U32",
    "uint64_t": "U64",
}
NONCANONICAL_INTEGER_TYPES = {
    "int_least8_t",
    "int_least16_t",
    "int_least32_t",
    "int_least64_t",
    "uint_least8_t",
    "uint_least16_t",
    "uint_least32_t",
    "uint_least64_t",
    "int_fast8_t",
    "int_fast16_t",
    "int_fast32_t",
    "int_fast64_t",
    "uint_fast8_t",
    "uint_fast16_t",
    "uint_fast32_t",
    "uint_fast64_t",
    "intptr_t",
    "uintptr_t",
    "intmax_t",
    "uintmax_t",
}
FLEXIBLE_TYPES = (
    set(CANONICAL_TYPE_SUBSTITUTIONS)
    | NONCANONICAL_INTEGER_TYPES
    | {
        "double",
        "float",
        "int",
        "long",
        "ptrdiff_t",
        "short",
        "signed",
        "size_t",
        "unsigned",
    }
)


def lexical(source, wide_literals=None):
    """Preserve source positions while collecting comments and masking text."""
    output = list(source)
    comments = []
    index = 0
    while index < len(source):
        boundary = LEXICAL_BOUNDARY.search(source, index)
        if boundary is None:
            break

        index = boundary.start()
        if source.startswith("//", index):
            end = source.find("\n", index + 2)
            end = len(source) if end < 0 else end
            comments.append((index, end, source[index + 2 : end]))
        elif source.startswith("/*", index):
            end = source.find("*/", index + 2)
            end = len(source) if end < 0 else end + 2
            content_end = end - 2 if source[end - 2 : end] == "*/" else end
            comments.append((index, end, source[index + 2 : content_end]))
        else:
            raw = RAW_STRING.match(source, index)
            if raw:
                marker = ")" + raw.group(1) + '"'
                found = source.find(marker, raw.end())
                end = len(source) if found < 0 else found + len(marker)
            elif (
                source[index] == "'"
                and index > 0
                and index + 1 < len(source)
                and source[index - 1].isalnum()
                and source[index + 1].isalnum()
            ):
                index += 1
                continue
            elif boundary.group()[-1] in "\"'":
                quote = boundary.group()[-1]
                end = boundary.end()
                while end < len(source):
                    if source[end] == "\\":
                        end += 2
                    elif source[end] == quote:
                        end += 1
                        break
                    else:
                        end += 1
            else:
                index += 1
                continue

            # Collect wide literals in the existing lexical pass so later
            # checks can distinguish them from examples inside comments/text.
            if wide_literals is not None and source[index] == "L":
                wide_literals.append(index)

        for position in range(index, min(end, len(source))):
            if output[position] != "\n":
                output[position] = " "

        index = end

    return "".join(output), comments


def line_at(source, offset):
    return source.count("\n", 0, offset) + 1


def implementation_type_definitions(path, parsed=None):
    """Find namespace-scope type definitions emitted by one implementation."""
    if path.suffix not in IMPLEMENTATIONS:
        return []

    if parsed is not None and path in parsed:
        source, code = parsed[path]
    else:
        source = path.read_text(encoding="utf-8")
        code, _ = lexical(source)

    definitions = []
    for match in IMPLEMENTATION_TYPE_DEFINITION.finditer(code):
        if code.count("{", 0, match.start()) != code.count("}", 0, match.start()):
            continue

        opening = code.find("{", match.end())
        terminator = code.find(";", match.end())
        if opening < 0 or (terminator >= 0 and terminator < opening):
            continue

        definitions.append(
            (match.group(1) or match.group(2), line_at(source, match.start()))
        )

    return definitions


def duplicate_implementation_type_errors(paths, selected, parsed=None):
    """Reject different implementation files that publish one type identity."""
    definitions = {}
    for path in paths:
        for name, line in implementation_type_definitions(path, parsed):
            definitions.setdefault(name, []).append((path, line))

    selected = set(selected)
    errors = []
    for name, locations in sorted(definitions.items()):
        owners = {path for path, _ in locations}
        if len(owners) < 2:
            continue

        rendered = ", ".join(f"{path}:{line}" for path, line in sorted(locations))
        for path, line in locations:
            if path in selected:
                errors.append(
                    f"{path}:{line}: implementation type '{name}' is defined in "
                    f"multiple .cpp files ({rendered}); move one shared definition "
                    "to a header or give distinct fixtures distinct names"
                )

    return errors


def pascal_name(value):
    words = []
    for word in value.split("_"):
        converted = word[:1].upper() + word[1:]
        converted = re.sub(
            r"(?<=\d)[a-z]", lambda match: match.group(0).upper(), converted
        )

        words.append(converted)

    return "".join(words)


def direct_namespace_types(code, declaration):
    opening = code.find("{", declaration.start(), declaration.end())
    if opening < 0:
        return []

    depth = 1
    closing = opening + 1
    while closing < len(code) and depth:
        depth += code[closing] == "{"
        depth -= code[closing] == "}"
        closing += 1

    owned_types = []
    for owned in OWNED_TYPE_DECLARATION.finditer(code, opening + 1, closing - 1):
        prefix = code[opening + 1 : owned.start()]
        if prefix.count("{") == prefix.count("}"):
            owned_types.append(owned)

    return owned_types


def source_location_extension(expected_namespace, expected_object, namespace, code):
    return (
        namespace == "std"
        and expected_object == "SourceLocation"
        and expected_namespace.endswith("::Compile")
        and re.search(r"\bclass\s+source_location\b", code)
        and re.search(r"\bstruct\s+__impl\b", code)
        and "__builtin_source_location" in code
    )


def compiler_prelude(path, relative, expected_object, source):
    c_header = path.with_suffix(".h")
    c_include = relative.with_suffix(".h").as_posix()
    return (
        expected_object == pascal_name(relative.parts[0])
        and c_header.is_file()
        and f'#include "{c_include}"' in source
    )


def private_header(path, code):
    """Recognize a header's explicit SDK publication policy."""
    return path.suffix in HEADERS and bool(PRIVATE_HEADER_MARKER.search(code))


def private_header_errors(path, source, code):
    """Keep private header classification exact and visible in its preamble."""
    uses = list(PRIVATE_HEADER_TOKEN.finditer(code))
    if not uses:
        return []

    declarations = list(PRIVATE_HEADER_MARKER.finditer(code))
    if path.suffix not in HEADERS:
        return [
            f"{path}:{line_at(source, uses[0].start())}: "
            "TOOLCHAIN_PRIVATE_HEADER classifies .h and .hpp files"
        ]

    if len(uses) != 1 or len(declarations) != 1:
        return [
            f"{path}:{line_at(source, uses[0].start())}: private headers "
            "declare exactly '#define TOOLCHAIN_PRIVATE_HEADER 1'"
        ]

    include = re.search(r"(?m)^[ \t]*#[ \t]*include\b", code)
    if include and declarations[0].start() > include.start():
        return [
            f"{path}:{line_at(source, declarations[0].start())}: private "
            "header classification precedes includes"
        ]

    return []


def header_identity_errors(path, root, source, code):
    """Match each public C++ header to its namespace and primary object."""
    if private_header(path, code):
        return []

    source_root = root / "source"
    if path.suffix != ".hpp" or not path.is_relative_to(source_root):
        return []
    relative = path.relative_to(source_root)
    if len(relative.parts) < 2:
        return []

    expected_namespace = "::".join(pascal_name(part) for part in relative.parts[:-1])
    expected_object = pascal_name(relative.stem)
    prelude = compiler_prelude(path, relative, expected_object, source)
    errors = []
    if not re.search(r"^#pragma\s+once\s*$", source, re.MULTILINE):
        errors.append(f"{path}:1: public C++ headers begin with '#pragma once'")

    namespaces = list(HEADER_NAMESPACE.finditer(code))
    for declaration in namespaces:
        namespace = declaration.group(1)
        if namespace != expected_namespace and not source_location_extension(
            expected_namespace, expected_object, namespace, code
        ):
            errors.append(
                f"{path}:{line_at(source, declaration.start())}: public header namespaces match '{expected_namespace}'"
            )

    if not namespaces and not prelude:
        errors.append(f"{path}:1: public header namespace is '{expected_namespace}'")

    owned_types = [
        owned
        for declaration in namespaces
        if declaration.group(1) == expected_namespace
        for owned in direct_namespace_types(code, declaration)
    ]

    owned_names = [owned.group(1) or owned.group(2) for owned in owned_types]
    owns_object = expected_object in owned_names
    if not owns_object and not prelude:
        errors.append(f"{path}:1: public header primary object is '{expected_object}'")

    for owned, name in zip(owned_types, owned_names):
        if not prelude and name != expected_object:
            errors.append(
                f"{path}:{line_at(source, owned.start())}: public header "
                f"top level types nest under '{expected_object}'"
            )

    return errors


def condition_in_c(kind, expression):
    """Evaluate explicit language guards. Other build settings remain unknown."""
    if kind == "else":
        return True
    if kind in {"if", "elif"}:
        test = CPLUSPLUS_TEST.fullmatch(expression)
        return bool(test.group(1)) if test else None
    if expression == "__cplusplus":
        return kind in {"ifndef", "elifndef"}
    return None


def c_header_api_errors(path, source, code):
    """Report the first C++ namespace or class a C reader could encounter."""
    if path.suffix != ".h":
        return []

    declarations = {
        line_at(source, match.start())
        for pattern in (HEADER_NAMESPACE, CPP_CLASS)
        for match in pattern.finditer(code)
    }
    if not declarations:
        return []

    # In C, __cplusplus is undefined. Either arm of an unrelated feature
    # switch can be compiled, even when the formatter's host selects only one.
    lines = code.splitlines()
    physical = source.splitlines()
    branches = []
    visible = True
    index = 0
    while index < len(lines):
        end = logical_end(physical, index)
        kind = directive(lines[index])
        if kind == "endif" and branches:
            visible, _ = branches.pop()
        elif kind in CONDITIONAL_DIRECTIVES:
            if kind in {"if", "ifdef", "ifndef"}:
                branches.append((visible, visible))
            condition = re.sub(r"\\[ \t]*\n", "", "\n".join(lines[index : end + 1]))
            condition = re.sub(r"^\s*#\s*\w+\s*", "", condition).strip()
            if branches:
                outer, remaining = branches[-1]
                matches_c = condition_in_c(kind, condition)
                visible = remaining and matches_c is not False
                branches[-1] = (outer, remaining and matches_c is not True)
        elif visible:
            for line in range(index + 1, end + 2):
                if line in declarations:
                    return [
                        f"{path}:{line}: guard C++ namespaces and classes in .h with __cplusplus"
                    ]
        index = end + 1
    return []


def namespace_errors(path, source, code):
    errors = []
    for match in USING_NAMESPACE.finditer(code):
        line = line_at(source, match.start())
        if path.suffix in HEADERS:
            errors.append(
                f"{path}:{line}: headers express namespace ownership with declarations and qualified names"
            )
        elif path.suffix in IMPLEMENTATIONS and not MODULE_NAMESPACE.fullmatch(
            match.group(1).strip()
        ):
            parts = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", match.group(1))
            correction = (
                f"; replace this declaration with 'using namespace "
                f"{parts[0]}::{parts[1]};'"
                if len(parts) > 2
                else ""
            )

            errors.append(
                f"{path}:{line}: implementation imports use "
                f"'using namespace SDK::Module;'{correction}"
            )

    if path.suffix in IMPLEMENTATIONS:
        for match in SELECTIVE_USING.finditer(code):
            name = re.sub(r"\s+", "", match.group(1))
            errors.append(
                f"{path}:{line_at(source, match.start())}: selective import "
                f"'using {name};' hides namespace ownership; keep the "
                "namespace qualifier at each use"
            )

    if path.suffix in IMPLEMENTATIONS:
        for match in NAMESPACE_DECLARATION.finditer(code):
            errors.append(
                f"{path}:{line_at(source, match.start())}: implementation namespace access uses 'using namespace SDK::Module;'"
            )

    return errors


def implementation_header_errors(path, root, source):
    """Require an implementation's matching header as its first local include."""
    if path.suffix != ".cpp":
        return []

    header = path.with_suffix(".hpp")
    if not header.is_file():
        return []

    source_root = root / "source"
    if header.is_relative_to(source_root):
        expected = header.relative_to(source_root).as_posix()
    else:
        expected = header.relative_to(root).as_posix()

    first = re.search(r'^\s*#\s*include\s+([<"][^>"]+[>"])', source, re.MULTILINE)
    if first and first.group(1) == f'"{expected}"':
        return []

    return [f'{path}:1: implementation begins with its matching header "{expected}"']


def platform_header_errors(path, source, code):
    """Keep target selection inside implementation sources."""
    if path.suffix != ".hpp" or private_header(path, code):
        return []

    errors = []
    for line, text in enumerate(source.splitlines(), 1):
        if PLATFORM_INCLUDE.search(text):
            errors.append(
                f"{path}:{line}: public headers include target independent SDK contracts"
            )

        current = directive(text)
        if current in {"if", "ifdef", "ifndef", "elif", "elifdef", "elifndef"}:
            if PLATFORM_CONDITION.search(text):
                errors.append(
                    f"{path}:{line}: public headers express one target independent contract"
                )

    return errors


def system_include_errors(path, source, code, allowed=(), allow_cpp=False):
    """Keep system includes on the compact C header surface."""
    errors = []
    for line, text in enumerate(code.splitlines(), 1):
        include = SYSTEM_INCLUDE.match(text)
        if (
            include
            and not allow_cpp
            and not include.group(1).endswith(".h")
            and include.group(1) not in allowed
        ):
            errors.append(
                f"{path}:{line}: system includes use C headers ending in '.h'; "
                "C++ library headers expand the compilation surface"
            )

    return errors


def source_digest(source):
    """Protect reviewed code spelling while allowing ordinary layout and prose edits."""
    _, comments = lexical(source)
    chars = list(source)
    for start, end, _ in comments:
        chars[start:end] = " " * (end - start)
    code = "".join(chars)
    tokens = re.finditer(
        r'(?:u8|u|U|L)?R"(?P<delimiter>[^ ()\\\t\r\n]{0,16})\(.*?\)(?P=delimiter)"|'
        r"(?:u8|u|U|L)?(?:\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')|"
        r"[A-Za-z_][A-Za-z_0-9]*|(?:[0-9]|\.[0-9])(?:[eEpP][+-]|[\w.]|'(?=\w))*|"
        r"%:%:|<=>|<<=|>>=|->\*|\.\.\.|::|->|&&|\|\||\+\+|--|<<|>>|"
        r"==|!=|<=|>=|\+=|-=|\*=|/=|%=|&=|\|=|\^=|\.\*|##|<:|:>|<%|%>|%:|\S",
        code,
        re.DOTALL,
    )
    digest = hashlib.sha256()
    for token in tokens:
        spelling = token.group().encode()
        digest.update(str(len(spelling)).encode() + b":" + spelling)
    return digest.hexdigest()


def declaration_errors(path, root, project, source, code):
    """Keep C++ ownership on complete declarations and ordinary state."""
    if path.suffix not in HEADERS | IMPLEMENTATIONS:
        return []

    relative = path.relative_to(root).as_posix()
    source_key = (project, relative)
    errors = []
    expected_digest = LOCKED_TOKEN_DIGESTS.get(source_key)
    if expected_digest is not None:
        digest = source_digest(source)
        if digest != expected_digest:
            errors.append(
                f"{path}:1: locked source changed; an approved Toolchain digest update must accompany edits"
            )

    for match in NAMED_CAST.finditer(code):
        if source_key in LOCKED_TOKEN_DIGESTS:
            continue

        native = NATIVE_CAST_TARGET.match(code, match.start())
        if native and native.groups() in APPROVED_NATIVE_CASTS.get(source_key, ()):
            continue

        errors.append(
            f"{path}:{line_at(source, match.start())}: named casts use the owning project's reviewed data conversion boundary"
        )

    for match in re.finditer(r"\bmutable\b", code):
        errors.append(
            f"{path}:{line_at(source, match.start())}: state changing operations use their owner contract"
        )

    for match in re.finditer(r"\bfriend\b", code):
        errors.append(
            f"{path}:{line_at(source, match.start())}: friend declarations are forbidden"
        )

    for match in FORWARD_DECLARATION.finditer(code):
        if match.group(0).strip() in APPROVED_OPAQUE_DECLARATIONS.get(source_key, ()):
            continue
        errors.append(
            f"{path}:{line_at(source, match.start())}: declarations include their complete owner"
        )

    return errors


def unsafe_token_errors(path, analysis):
    """Reject unsafe shortcuts without treating comments or strings as code."""
    messages = {
        "wchar_t": "wchar_t is forbidden; use UTF-8 and keep UTF-16 at Windows API boundaries",
        "WCHAR": "WCHAR is forbidden; a typedef does not exempt wchar_t storage",
        "__builtin_unreachable": "__builtin_unreachable is forbidden; handle failure or terminate explicitly",
        "standard_unreachable": "std::unreachable is forbidden; handle failure or terminate explicitly",
        "assume_unreachable": "__assume(0) is forbidden; handle failure or terminate explicitly",
    }
    errors = [
        f"{path}:{line_at(analysis.source, match.start())}: {messages[match.lastgroup]}"
        for match in re.finditer(
            r"\b(?:(?P<wchar_t>wchar_t)\b|(?P<WCHAR>WCHAR)\b|"
            r"(?P<__builtin_unreachable>__builtin_unreachable)\b|"
            r"(?P<standard_unreachable>std\s*::\s*unreachable)\b|"
            r"(?P<assume_unreachable>__assume\s*\(\s*(?:0|false)\s*\)))",
            analysis.code,
        )
    ]
    errors.extend(
        f"{path}:{line_at(analysis.source, offset)}: wide literals are forbidden; use UTF-8 text and convert at Windows API boundaries"
        for offset in analysis.wide_literals
    )
    return errors


def lambda_errors(path, analysis):
    """Give callbacks names before they are supplied to another operation."""
    tokens = analysis.tokens
    brackets = analysis.delimiters["["]
    braces = analysis.delimiters["{"]
    errors = []
    for opening, closing in brackets.items():
        if opening >= closing or tokens[opening + 1][0] == "[":
            continue
        if opening > 0 and tokens[opening - 1][0] in {"]", "operator"}:
            continue
        cursor = closing + 1
        while cursor < len(tokens) and tokens[cursor][0] not in {
            "{",
            ";",
            "=",
            "}",
            ",",
        }:
            if tokens[cursor][0] == "<":
                depth = 1
                cursor += 1
                while cursor < len(tokens) and depth:
                    depth += tokens[cursor][0] == "<"
                    depth -= tokens[cursor][0].count(">")
                    cursor += 1
            elif tokens[cursor][0] in {"(", "["}:
                pair = analysis.delimiters[tokens[cursor][0]].get(cursor)
                if pair is None:
                    break
                cursor = pair + 1
            else:
                cursor += 1
        if cursor >= len(tokens) or tokens[cursor][0] != "{" or cursor not in braces:
            continue
        # An array subscript can precede a function call or a control body.
        # Capture lists instead begin an expression or follow a return.
        previous = tokens[opening - 1][0] if opening else ""
        if previous not in {"=", "(", ",", "return", ":", "?", "+", "{", ""}:
            continue
        following = braces[cursor] + 1
        immediate = following < len(tokens) and tokens[following][0] == "("
        if previous != "=" or immediate:
            errors.append(
                f"{path}:{line_at(analysis.source, tokens[opening][1])}: assign lambda callbacks to named variables before use"
            )
    return errors


def comment_errors(path, analysis):
    """Keep project terminology and avoid restating the View contract."""
    errors = []
    for start, _, comment in analysis.comments:
        if re.search(r"\bborrowed\b", comment, re.IGNORECASE):
            errors.append(
                f"{path}:{line_at(analysis.source, start)}: borrowed is prohibited comment terminology; describe the actual access and lifetime"
            )
        if re.search(
            r"caller keeps (?:the )?View storage valid until construction returns",
            comment,
            re.IGNORECASE,
        ):
            errors.append(
                f"{path}:{line_at(analysis.source, start)}: explain the operation's copying or allocation instead of restating the View contract"
            )
    return errors


def public_type_scope(analysis, index):
    """Recognize public associated types without a spelling exception list."""
    tokens = analysis.tokens
    containing = [
        opening
        for opening, closing in analysis.delimiters["{"].items()
        if opening < index < closing
    ]
    if not containing:
        return False
    opening = max(containing)
    if executable_scope(tokens, opening, analysis.delimiters["("]):
        return False
    start = opening - 1
    while start >= 0 and tokens[start][0] not in {";", "{", "}"}:
        start -= 1
    kinds = [
        token for token, _, _ in tokens[start + 1 : opening]
        if token in {"class", "struct", "union"}
    ]
    if not kinds:
        return False
    public = kinds[-1] != "class"
    cursor = opening + 1
    while cursor < index:
        word = tokens[cursor][0]
        if word in {"public", "protected", "private"} and tokens[cursor + 1][0] == ":":
            public = word == "public"
        if word in "({[" and cursor in analysis.delimiters[word]:
            cursor = analysis.delimiters[word][cursor]
        cursor += 1
    return public


def type_aliases(analysis):
    """Locate aliases and the lexical region in which their names apply."""
    tokens = analysis.tokens
    braces = analysis.delimiters["{"]
    for index, (word, _, _) in enumerate(tokens):
        if word != "using" or index + 2 >= len(tokens) or tokens[index + 2][0] != "=":
            continue
        end = index + 3
        while end < len(tokens) and tokens[end][0] != ";":
            if tokens[end][0] in "({[" and end in analysis.delimiters[tokens[end][0]]:
                end = analysis.delimiters[tokens[end][0]][end]
            end += 1
        if end == len(tokens):
            continue
        containing = [opening for opening, closing in braces.items() if opening < index < closing]
        scope = max(containing) if containing else None
        stop = braces[scope] if scope is not None else len(tokens)
        yield index, end, scope, stop


def alias_errors(path, analysis):
    """Aliases belong to public type contracts, never local spelling shortcuts."""
    errors = [
        f"{path}:{line_at(analysis.source, analysis.tokens[index][1])}: type aliases define public associated types; spell this shorthand's target explicitly"
        for index, _, _, _ in type_aliases(analysis)
        if not public_type_scope(analysis, index)
    ]
    if path.suffix in {".cpp", ".hpp"}:
        errors.extend(
            f"{path}:{line_at(analysis.source, start)}: type aliases define public associated types; spell this shorthand's target explicitly"
            for index, (word, start, _) in enumerate(analysis.tokens)
            if word == "typedef" and not public_type_scope(analysis, index)
        )
    return errors


def expand_aliases(path, analysis):
    """Expand ordinary named types while preserving scope, text and API members.

    Declarator aliases and shadowed names need a human decision. Their meaning
    cannot be preserved by substituting a type spelling into every use.
    """
    tokens = analysis.tokens
    source = analysis.source
    replacements = []
    for index, end, scope, stop in reversed(list(type_aliases(analysis))):
        if public_type_scope(analysis, index):
            continue
        target = source[tokens[index + 3][1] : tokens[end][1]].strip()
        name = tokens[index + 1][0]
        words = [word for word, _, _ in tokens[index + 3 : end]]
        depth = 0
        ordinary = bool(words)
        for word in words:
            if word == "<":
                depth += 1
            elif word in {">", ">>"}:
                depth -= len(word)
            elif depth == 0 and not (re.fullmatch(r"[A-Za-z_]\w*", word) or word == "::"):
                ordinary = False
            if word in {"typename", "const", "volatile", "decltype"} and depth == 0:
                ordinary = False
        if not ordinary or depth != 0:
            if not re.fullmatch(r"__underlying_type\s*\(\s*[A-Za-z_]\w*\s*\)", target):
                continue
        if index and tokens[index - 1][0] in {">", ">>"}:
            continue
        if any(tokens[index][1] <= start < tokens[end][2] for start, _, _ in analysis.comments):
            continue
        line_end = source.find("\n", tokens[end][2])
        line_end = len(source) if line_end < 0 else line_end
        if source[tokens[end][2]:line_end].lstrip().startswith(("//", "/*")):
            continue
        # Header aliases outside a type can be used by other translation units.
        # Keep them visible until those callers can be migrated together.
        if path.suffix in HEADERS and (scope is None or not enclosing_type(tokens, index, analysis.delimiters["{"])):
            continue
        if scope is not None and path.suffix in HEADERS and enclosing_type(tokens, index, analysis.delimiters["{"]):
            # Out of line members can use private aliases in another file.
            # A single file rewrite cannot migrate those uses safely.
            cursor = scope + 1
            segment = []
            external = False
            while cursor < stop:
                word = tokens[cursor][0]
                if word == "{" and cursor in analysis.delimiters["{"]:
                    cursor = analysis.delimiters["{"][cursor]
                    segment = []
                elif word == ";":
                    if "(" in segment and "=" not in segment and not any(token in {"using", "typedef", "static_assert"} for token in segment):
                        external = True
                        break
                    segment = []
                else:
                    segment.append(word)
                cursor += 1
            if external:
                continue
        directive_text = "\n".join(
            line for line in analysis.code.splitlines() if directive(line)
        )
        if re.search(r"\b" + re.escape(name) + r"\b", directive_text):
            continue
        references = []
        safe = True
        for cursor in range(end + 1, stop):
            word, start, finish = tokens[cursor]
            if word != name:
                continue
            if "," in target:
                enclosing = [
                    begin for begin, finish in analysis.delimiters["("].items()
                    if begin < cursor < finish
                ]
                nearest = max(enclosing) if enclosing else None
                if nearest is not None and nearest > 0 and tokens[nearest - 1][0].isupper():
                    safe = False
                    break
            previous = tokens[cursor - 1][0]
            following = tokens[cursor + 1][0] if cursor + 1 < len(tokens) else ""
            if previous in {".", "->", "::"}:
                continue
            declaration = (
                (re.fullmatch(r"[A-Za-z_]\w*", previous) and previous not in {"return", "new", "delete", "case", "typename"})
                or previous in {"*", "&", "&&", ">", ">>"}
            ) and following in {"=", ";", ",", ")", "(", "[", "{"}
            if declaration or previous in {"using", "class", "struct", "union"}:
                safe = False
                break
            references.append((start, finish, target))
        if not safe:
            continue
        start = tokens[index][1]
        finish = tokens[end][2]
        line_start = source.rfind("\n", 0, start) + 1
        line_end = source.find("\n", finish)
        line_end = len(source) if line_end < 0 else line_end + 1
        if not source[line_start:start].strip() and not source[finish:line_end].strip():
            start, finish = line_start, line_end
        replacements = references + [(start, finish, "")]
        for start, finish, text in sorted(replacements, reverse=True):
            source = source[:start] + text + source[finish:]
        return source
    return source


def object_initializers(analysis):
    """Separate object construction from blocks, arrays and record literals."""
    tokens = analysis.tokens
    braces = analysis.delimiters["{"]
    parentheses = analysis.delimiters["("]
    arrays = {
        tokens[index - 1][0]
        for index, (word, _, _) in enumerate(tokens)
        if word == "[" and index > 1
        and re.fullmatch(r"[A-Za-z_]\w*", tokens[index - 1][0])
        and re.fullmatch(r"[A-Za-z_]\w*", tokens[index - 2][0])
    }
    for opening, closing in braces.items():
        if opening >= closing or opening == 0:
            continue
        previous = tokens[opening - 1][0]
        member = (
            opening >= 2
            and tokens[opening - 2][0] in {":", ","}
            and re.fullmatch(r"[A-Za-z_]\w*", previous) is not None
        )
        if executable_scope(tokens, opening, parentheses) and not member:
            continue
        start = opening - 1
        while start >= 0 and tokens[start][0] not in {";", "{", "}", "(", ")"}:
            start -= 1
        prefix = [word for word, _, _ in tokens[start + 1 : opening]]
        if any(word in {"namespace", "class", "struct", "union", "enum", "requires"} for word in prefix):
            continue
        if previous in CONTROL | {"extern", "]"}:
            continue
        if opening + 1 < closing and tokens[opening + 1][0] == ".":
            continue
        if previous in arrays or (previous == "=" and "]" in prefix):
            continue
        named = bool(re.fullmatch(r"[A-Za-z_]\w*", previous)) and previous not in STATEMENTS
        named = named or previous in {">", ">>"}
        assigned = previous == "=" and declaration(tokens[start + 1 : opening - 1])
        if named or assigned:
            yield opening, closing, assigned


def initializer_errors(path, analysis):
    if path.suffix not in {".cpp", ".hpp"}:
        return []
    return [
        f"{path}:{line_at(analysis.source, analysis.tokens[opening][1])}: object construction uses parentheses; this initializer needs explicit review"
        for opening, _, _ in object_initializers(analysis)
    ]


def parenthesize_initializers(path, analysis):
    """Use direct construction without changing array and designated literals.

    Empty variable construction needs an explicit temporary because Value v()
    declares a function. Empty member initialization already has a receiver.
    """
    if path.suffix not in {".cpp", ".hpp"}:
        return analysis.source
    source = analysis.source
    tokens = analysis.tokens
    replacements = []
    for opening, closing, assigned in object_initializers(analysis):
        before = tokens[opening - 1][0]
        if assigned:
            start = opening - 2
            while start > 0 and tokens[start - 1][0] not in {";", "{", "}", "(", ")"}:
                start -= 1
            prefix = [word for word, _, _ in tokens[start : opening - 2]]
            if not prefix or any(word in {"*", "&", "&&", "auto"} for word in prefix):
                continue
            spelling = source[tokens[start][1]:tokens[opening - 2][1]].strip()
            spelling = re.sub(r"^(?:(?:static|thread_local|constexpr|constinit|const|volatile)\s+)+", "", spelling)
            replacements.extend([
                (tokens[opening][1], tokens[opening][2], spelling + "("),
                (tokens[closing][1], tokens[closing][2], ")"),
            ])
            continue
        if not source[tokens[opening][2]:tokens[closing][1]].strip():
            index = opening - 2
            # A constructor member initializer is already unambiguous.
            member = index >= 0 and tokens[index][0] in {":", ","}
            if not member:
                start = opening - 1
                while start > 0 and tokens[start - 1][0] not in {";", "{", "}", "(", ")", "="}:
                    start -= 1
                prefix = [word for word, _, _ in tokens[start : opening - 1]]
                variable = (
                    prefix and before not in {">", ">>"}
                    and tokens[opening - 2][0] != "::"
                    and prefix[0] not in STATEMENTS | {"new", "co_await"}
                    and not any(word in {"?", ":", ",", "[", "]", "+", "-", "||", "&&"} for word in prefix)
                )
                if variable:
                    # Value v{} becomes Value v = Value(), preserving value
                    # initialization for scalar values as well as class values.
                    type_start = tokens[start][1]
                    type_end = tokens[opening - 1][1]
                    spelling = source[type_start:type_end].strip()
                    if any(word in {"*", "&", "&&", "auto"} for word in prefix):
                        continue
                    spelling = re.sub(r"^(?:(?:static|thread_local|constexpr|constinit|const|volatile)\s+)+", "", spelling)
                    replacements.append((tokens[opening][1], tokens[closing][2], " = " + spelling + "()"))
                    continue
        replacements.extend([
            (tokens[opening][1], tokens[opening][2], "("),
            (tokens[closing][1], tokens[closing][2], ")"),
        ])
    for start, end, value in sorted(replacements, reverse=True):
        source = source[:start] + value + source[end:]
    return source


def condition_errors(path, analysis):
    """Keep conditional operations explicit without changing short-circuit order."""
    tokens = analysis.tokens
    parentheses = analysis.delimiters["("]
    braces = analysis.delimiters["{"]
    unevaluated = {"sizeof", "alignof", "decltype", "noexcept"}
    mutations = {
        "=",
        "+=",
        "-=",
        "*=",
        "/=",
        "%=",
        "&=",
        "|=",
        "^=",
        "<<=",
        ">>=",
        "++",
        "--",
    }
    errors = []
    for index, (keyword, start, _) in enumerate(tokens):
        if keyword != "if" or index + 1 >= len(tokens):
            continue
        opening = index + 1
        if tokens[opening][0] != "(" or opening not in parentheses:
            continue
        closing = parentheses[opening]
        selected = []
        cursor = opening + 1
        while cursor < closing:
            token = tokens[cursor][0]
            if token == "{" and executable_scope(tokens, cursor, parentheses):
                cursor = braces.get(cursor, cursor) + 1
                continue
            if token in unevaluated and cursor + 1 in parentheses:
                cursor = parentheses[cursor + 1] + 1
                continue
            if token == ";":
                selected = []
            else:
                selected.append(cursor)
            cursor += 1
        compound = any(
            tokens[position][0] in {"||", "and", "or"}
            or (
                tokens[position][0] == "&&"
                and (
                    tokens[position + 1][0] not in {">", ">>", ","}
                    or analysis.code[
                        tokens[position][2] : tokens[position + 1][1]
                    ].strip()
                )
            )
            for position in selected
        )
        for position in selected:
            token = tokens[position][0]
            if token in mutations:
                errors.append(
                    f"{path}:{line_at(analysis.source, start)}: if conditions compare values; move assignments and increments to preceding statements"
                )
                break
            if not compound:
                continue
            previous = tokens[position - 1][0]
            call = token == "(" and (
                previous in {")", "]", "}"}
                or (
                    previous not in {"and", "or", "not"}
                    and bool(re.fullmatch(r"[A-Za-z_]\w*", previous))
                )
            )
            if token == "(" and previous in {">", ">>"}:
                # A template invocation ends with > or >>. Comparisons can
                # precede a grouped operand too, so require a matching <.
                depth = len(previous)
                cursor = position - 2
                while cursor > opening:
                    candidate = tokens[cursor][0]
                    if candidate in {"&&", "||", "and", "or", ";", "{", "}"}:
                        break
                    if candidate in {">", ">>"}:
                        depth += len(candidate)
                    elif candidate == "<":
                        depth -= 1
                        if depth == 0:
                            call = True
                            break
                    cursor -= 1
            if call:
                errors.append(
                    f"{path}:{line_at(analysis.source, start)}: compound if conditions use named results; keep calls and mutations in preceding statements or separate guards"
                )
                break
    return errors


def enclosing_executable(tokens, index, braces, parentheses):
    return any(
        opening < index < closing and executable_scope(tokens, opening, parentheses)
        for opening, closing in braces.items()
        if opening < closing
    )


def enclosing_type(tokens, index, braces):
    containing = [
        opening
        for opening, closing in braces.items()
        if opening < closing and opening < index < closing
    ]

    if not containing:
        return ""

    opening = max(containing)
    start = opening - 1
    while start >= 0 and tokens[start][0] not in {";", "{", "}"}:
        start -= 1

    declaration = [token for token, _, _ in tokens[start + 1 : opening]]
    for keyword in ("class", "struct", "union"):
        if keyword in declaration:
            position = declaration.index(keyword) + 1
            if position < len(declaration):
                return declaration[position]

    return ""


def parameter_declarations(tokens):
    """Recognize the declaration shape of one C++ parameter sequence."""
    if not tokens:
        return True

    parts = []
    start = 0
    angle_depth = 0
    parenthesis_depth = 0
    bracket_depth = 0
    for index, token in enumerate(tokens):
        angle_depth += token == "<"
        angle_depth -= token == ">"
        parenthesis_depth += token == "("
        parenthesis_depth -= token == ")"
        bracket_depth += token == "["
        bracket_depth -= token == "]"
        if (
            token == ","
            and angle_depth == 0
            and parenthesis_depth == 0
            and bracket_depth == 0
        ):
            parts.append(tokens[start:index])

            start = index + 1

    parts.append(tokens[start:])

    builtins = {
        "bool",
        "char",
        "double",
        "float",
        "int",
        "long",
        "short",
        "signed",
        "unsigned",
        "void",
        "wchar_t",
    }

    for part in parts:
        if "=" in part:
            part = part[: part.index("=")]

        words = [
            token for token in part if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", token)
        ]

        if len(words) >= 2:
            continue

        if len(words) == 1 and (
            words[0] in builtins
            or words[0] in {"type", "value_type"}
            or words[0].endswith("_type")
            or words[0][:1].isupper()
            or "*" in part
            or "&" in part
            or "&&" in part
        ):
            continue

        return False

    return True


def executable_signature(tokens, brace, parentheses):
    """Identify a function body from the declaration before its opening brace."""
    if brace == 0:
        return False

    previous = tokens[brace - 1][0]
    if previous in {"else", "try", "do"} or previous == "]":
        return True

    start = brace - 1
    while start >= 0 and tokens[start][0] not in {";", "{", "}"}:
        # Default arguments can contain braces. Skip complete parameter lists
        # so those braces cannot hide the function declaration from this scan.
        if tokens[start][0] == ")" and start in parentheses:
            start = parentheses[start] - 1
            continue
        start -= 1

    signature = [token for token, _, _ in tokens[start + 1 : brace]]
    if not signature or first_word(tokens[start + 1 : brace]) in {
        "class",
        "enum",
        "namespace",
        "struct",
        "union",
    }:
        return False

    return any(
        opening > start
        and closing < brace
        and parameter_declarations(
            [token for token, _, _ in tokens[opening + 1 : closing]]
        )
        for opening, closing in parentheses.items()
        if opening < closing
    )


def trailing_return_errors(path, analysis):
    """Require explicit C++ function returns after the parameter list."""
    if path.suffix not in {".cpp", ".hpp"}:
        return []

    source, code = analysis.source, analysis.code
    tokens = analysis.tokens
    parentheses = analysis.delimiters["("]
    brackets = analysis.delimiters["["]
    braces = analysis.delimiters["{"]
    # Prefix depth makes executable scope membership constant time for every
    # candidate parameter list. Searching every brace range from every opening
    # parenthesis made this repository-wide rule quadratic on large functions.
    executable_depth = [0] * (len(tokens) + 1)
    for opening, closing in braces.items():
        if opening < closing and executable_scope(
            tokens,
            opening,
            parentheses,
        ):
            executable_depth[opening + 1] += 1
            executable_depth[closing] -= 1

    depth = 0
    for index in range(len(tokens)):
        depth += executable_depth[index]
        executable_depth[index] = depth

    errors = []
    # Parenthesis ranges are properly nested. Keeping their closing positions
    # identifies nested calls and function types without another range search.
    active_parentheses = []
    openings = sorted(index for index in parentheses if index < parentheses[index])
    for opening in openings:
        while active_parentheses and active_parentheses[-1] < opening:
            active_parentheses.pop()

        nested_parameter = bool(active_parentheses)
        active_parentheses.append(parentheses[opening])
        if (
            opening == 0
            or nested_parameter
            or executable_depth[opening]
            or any(
                left < opening < right
                for left, right in brackets.items()
                if left < right
            )
            or (opening >= 2 and tokens[opening - 2][0] in {".", ",", ":"})
        ):
            continue

        closing = parentheses[opening]
        if (
            tokens[opening - 1][0] == "operator"
            and closing + 1 < len(tokens)
            and tokens[closing + 1][0] == "("
        ):
            continue

        name_index = opening - 1
        name = tokens[name_index][0]
        if name == ")":
            symbol = parentheses.get(name_index)
            if (
                symbol is not None
                and symbol > 0
                and tokens[symbol - 1][0] == "operator"
            ):
                name_index = symbol - 1
                name = "operator"
        elif name == "]":
            symbol = brackets.get(name_index)
            if (
                symbol is not None
                and symbol > 0
                and tokens[symbol - 1][0] == "operator"
            ):
                name_index = symbol - 1
                name = "operator"
        elif (
            name
            in {
                "!",
                "!=",
                "%",
                "%=",
                "&",
                "&&",
                "&=",
                "*",
                "*=",
                "+",
                "++",
                "+=",
                "-",
                "--",
                "-=",
                "->",
                "->*",
                "/",
                "/=",
                "<",
                "<<",
                "<<=",
                "<=",
                "<=>",
                "=",
                "==",
                ">",
                ">=",
                ">>",
                ">>=",
                "^",
                "^=",
                "|",
                "|=",
                "||",
                "~",
            }
            and name_index > 0
            and tokens[name_index - 1][0] == "operator"
        ):
            name_index -= 1

            name = "operator"

        if (
            name != "operator"
            and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name)
            or name in CONTROL
            or name == "EXPORTED"
            or name.isupper()
            or name
            in {
                "alignas",
                "decltype",
                "noexcept",
                "requires",
                "sizeof",
                "static_assert",
            }
            or name == "main"
        ):
            continue

        if (
            name == "operator"
            and name_index == opening - 1
            and closing + 1 < len(tokens)
            and tokens[closing + 1][0] == "("
        ):
            continue

        end = closing + 1
        while end < len(tokens) and tokens[end][0] not in {";", "{", "}"}:
            end += 1

        if end == len(tokens):
            continue

        suffix = [token for token, _, _ in tokens[closing + 1 : end]]
        start = name_index - 1
        while start >= 0 and tokens[start][0] not in {";", "{", "}"}:
            start -= 1

        prefix = [token for token, _, _ in tokens[start + 1 : name_index]]
        angle_depth = 0
        for token in prefix:
            angle_depth += token == "<"
            angle_depth -= token == ">"

        if angle_depth > 0 or "." in prefix or "requires" in prefix:
            continue

        owner = enclosing_type(tokens, opening, braces)
        qualified_constructor = (
            opening >= 4
            and tokens[opening - 2][0] == "::"
            and tokens[opening - 3][0] == name
        )

        if (
            name == owner
            or qualified_constructor
            or (
                name != "operator"
                and opening >= 2
                and tokens[opening - 2][0] in {"operator", "~"}
            )
        ):
            continue

        significant = [
            token
            for token in prefix
            if token
            not in {
                "C_LINKAGE",
                "EXPORTED",
                "consteval",
                "constexpr",
                "explicit",
                "extern",
                "final",
                "friend",
                "inline",
                "override",
                "static",
                "virtual",
            }
        ]

        if opening >= 2 and tokens[opening - 2][0] == "::":
            owner_prefix = list(prefix)
            while (
                len(owner_prefix) >= 2
                and owner_prefix[-1] == "::"
                and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", owner_prefix[-2])
            ):
                owner_prefix = owner_prefix[:-2]

            owner_significant = [
                token
                for token in owner_prefix
                if token
                not in {
                    "C_LINKAGE",
                    "EXPORTED",
                    "consteval",
                    "constexpr",
                    "extern",
                    "inline",
                    "static",
                }
            ]

            if not owner_significant:
                continue

        parameter_words = [
            token
            for token, _, _ in tokens[opening + 1 : closing]
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", token)
        ]

        # Literal arguments initialize an object rather than declare function
        # parameters. The token stream omits numbers and quoted text.
        arguments = analysis.source[tokens[opening][2] : tokens[closing][1]].strip()
        if re.match(r"^(?:[0-9]|[+-]\s*[0-9]|(?:u8|u|U|L)?[\"'])", arguments):
            continue

        if (
            not significant
            or "=" in prefix
            or (suffix and suffix[0] == ":")
            or (name[:1].isupper() and "auto" not in prefix)
            or "operator" in prefix
            or not parameter_declarations(
                [token for token, _, _ in tokens[opening + 1 : closing]]
            )
            or ("constexpr" in prefix and "auto" not in prefix and not parameter_words)
        ):
            continue

        if "auto" in prefix and "->" in suffix:
            continue

        errors.append(
            f"{path}:{line_at(source, tokens[start + 1][1])}: C++ function declarations use trailing return types"
        )

    return errors


def raw_allocation_offsets(analysis, allow_placement_new=False, allowed_calls=()):
    tokens = analysis.raw_tokens
    offsets = []
    for index, (token, start, _) in enumerate(tokens):
        previous = tokens[index - 1][0] if index else ""
        following = tokens[index + 1][0] if index + 1 < len(tokens) else ""
        if token == "new":
            if previous == "operator":
                continue

            if previous == "<" and index >= 2 and tokens[index - 2][0] == "include":
                continue

            if (
                allow_placement_new
                and following == "("
                and index + 3 < len(tokens)
                and tokens[index + 2][0] == "address"
                and tokens[index + 3][0] == ")"
            ):
                continue

            offsets.append(start)
        elif token == "delete" and previous not in {"=", "operator"}:
            offsets.append(start)
        elif (
            token in RAW_ALLOCATORS and following == "(" and token not in allowed_calls
        ):
            offsets.append(start)

    return offsets


def approved_file(path, root, project, approved):
    """Match an exceptional owner by SDK identity and exact source path."""
    relative = path.relative_to(root).as_posix()
    return (project, relative) in approved


def native_formatter_file(path, root, project):
    """Recognize the build-only Clang tool without relaxing published code."""
    return (
        project == "toolchain"
        and path.relative_to(root).as_posix().startswith(NATIVE_FORMATTER_PREFIX)
    )


def raw_allocation_errors(path, root, project, analysis):
    source = analysis.source
    if approved_file(path, root, project, APPROVED_RAW_ALLOCATION_FILES):
        return []

    allow_placement_new = approved_file(
        path, root, project, APPROVED_PLACEMENT_NEW_FILES
    )

    allowed_calls = APPROVED_RAW_ALLOCATION_CALLS.get(
        (project, path.relative_to(root).as_posix()), ()
    )

    return [
        f"{path}:{line_at(source, offset)}: raw allocation is restricted to "
        "exact project paths approved in Toolchain's source policy"
        for offset in raw_allocation_offsets(
            analysis,
            allow_placement_new=allow_placement_new,
            allowed_calls=allowed_calls,
        )
    ]


def raw_memory_errors(path, root, project, analysis):
    """Keep byte operations behind Perimortem Data."""
    if path.suffix not in {".cpp", ".hpp", ".h"}:
        return []

    source = analysis.source
    errors = []
    for line, (text, code) in enumerate(
        zip(source.splitlines(), analysis.code.splitlines()), 1
    ):
        if directive(code) != "include":
            continue

        if re.match(r'^\s*#\s*include\s*[<"]string\.h[>"]', text):
            errors.append(
                f"{path}:{line}: <string.h> is forbidden here; use the owning byte API"
            )

    allowed_calls = APPROVED_RAW_MEMORY_CALLS.get(
        (project, path.relative_to(root).as_posix()), ()
    )
    tokens = analysis.raw_tokens
    for index, (token, start, _) in enumerate(tokens[:-1]):
        if (
            token in RAW_MEMORY_OPERATIONS
            and token not in allowed_calls
            and tokens[index + 1][0] == "("
        ):
            errors.append(
                f"{path}:{line_at(source, start)}: raw memory operation '{token}' belongs in Perimortem Data"
            )

    return errors


def flexible_type_offsets(analysis):
    """Locate noncanonical numeric vocabulary."""
    offsets = []
    for token, start, _ in analysis.raw_tokens:
        if token not in FLEXIBLE_TYPES:
            continue

        offsets.append((token, start))

    return offsets


def canonicalize_types(analysis):
    """Replace exact width compiler aliases with the project vocabulary."""
    source = analysis.source
    tokens = analysis.raw_tokens
    replacements = []
    for index, (token, start, end) in enumerate(tokens):
        replacement = CANONICAL_TYPE_SUBSTITUTIONS.get(token)
        if (
            token == "int"
            and index + 2 < len(tokens)
            and tokens[index + 1][0] == "main"
            and tokens[index + 2][0] == "("
        ):
            replacement = "S32"

        if replacement is None:
            continue

        if (
            index >= 2
            and tokens[index - 2][0] == "std"
            and tokens[index - 1][0] == "::"
        ):
            start = tokens[index - 2][1]

        replacements.append((start, end, replacement))

    for start, end, replacement in reversed(replacements):
        source = source[:start] + replacement + source[end:]

    return source


def flexible_type_errors(path, root, project, analysis):
    source = analysis.source
    if approved_file(
        path, root, project, APPROVED_FLEXIBLE_TYPE_FILES
    ) or native_formatter_file(path, root, project):
        return []

    contract = (
        "uses the fixed width project vocabulary; select U*, S*, R*, Count, "
        "or CppSize according to the value contract"
    )

    return [
        f"{path}:{line_at(source, offset)}: noncanonical numeric type '{token}' {contract}"
        for token, offset in flexible_type_offsets(analysis)
    ]


def standard_integer_includes(source, code):
    matches = []
    for match in STANDARD_INTEGER_INCLUDE.finditer(source):
        start = source.rfind("\n", 0, match.start()) + 1
        end = source.find("\n", match.start())
        end = len(source) if end < 0 else end
        if directive(code[start:end]) == "include":
            matches.append(match)

    return matches


def standard_integer_errors(path, root, project, source, code):
    """Keep standard integer headers and macros outside canonical sources."""
    if approved_file(path, root, project, APPROVED_STANDARD_INTEGER_FILES):
        return []

    errors = [
        f"{path}:{line_at(source, match.start())}: Toolchain supplies the canonical integer vocabulary; remove this standard integer header"
        for match in standard_integer_includes(source, code)
    ]

    errors.extend(
        f"{path}:{line_at(source, match.start())}: standard integer macro '{match.group(0)}' requires a canonical project expression"
        for match in STANDARD_INTEGER_MACRO.finditer(code)
    )

    return errors


def remove_standard_integer_headers(source, code):
    matches = standard_integer_includes(source, code)
    for match in reversed(matches):
        source = source[: match.start()] + source[match.end() :]

    return source


def directive(line):
    match = re.match(r"\s*#\s*([A-Za-z_][A-Za-z0-9_]*)", line)
    return match.group(1) if match else None


def logical_end(lines, index):
    while index + 1 < len(lines) and lines[index].rstrip().endswith("\\"):
        index += 1

    return index


def preprocessor_violations(source, code=None):
    """Locate missing paragraph boundaries around preprocessor regions."""
    lines = source.splitlines()
    code_lines = (lexical(source)[0] if code is None else code).splitlines()
    violations = []
    for index, line in enumerate(lines):
        current = directive(code_lines[index])
        if current in CONDITIONAL_DIRECTIVES:
            before = lines[index - 1] if index else ""
            end = logical_end(lines, index)
            after = lines[end + 1] if end + 1 < len(lines) else ""
            if before.strip():
                violations.append(
                    (
                        index,
                        index,
                        "conditional code has an empty line before its directive",
                    )
                )

            guard = re.fullmatch(r"\s*#\s*ifndef\s+(\w+)\s*", line)
            definition = re.fullmatch(r"\s*#\s*define\s+(\w+)\s*", after)
            guard_define = (
                guard is not None
                and definition is not None
                and guard.group(1) == definition.group(1)
            )
            if after.strip() and not guard_define:
                violations.append(
                    (
                        index,
                        end + 1,
                        "conditional code has an empty line after its directive",
                    )
                )

    definitions = []
    index = 0
    while index < len(lines):
        if directive(lines[index]) == "define":
            end = logical_end(lines, index)
            if definitions and definitions[-1][1] + 1 == index:
                definitions[-1] = (definitions[-1][0], end)
            else:
                definitions.append((index, end))

            index = end + 1
        else:
            index += 1

    for start, end in definitions:
        before = lines[start - 1] if start else ""
        after = lines[end + 1] if end + 1 < len(lines) else ""
        if (
            before.strip()
            and not before.lstrip().startswith(("//", "/*", "*"))
            and directive(before) not in CONDITIONAL_DIRECTIVES
        ):
            violations.append(
                (
                    start,
                    start,
                    "definition groups have an empty line before their first directive",
                )
            )

        if after.strip() and directive(after) not in CONDITIONAL_DIRECTIVES:
            violations.append(
                (
                    end,
                    end + 1,
                    "definition groups have an empty line after their final directive",
                )
            )

    return violations


def preprocessor_errors(path, analysis):
    """Keep definitions and conditional code in explicit source regions."""
    return [
        f"{path}:{line + 1}: {message}" for line, _, message in analysis.preprocessor
    ]


def first_word(tokens):
    for token, _, _ in tokens:
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", token):
            return token

    return ""


def declaration(tokens):
    words = [token for token, _, _ in tokens]
    if not words or words[0] in STATEMENTS or words[0] in CONTROL:
        return False

    if words[0] in DECLARATIONS or words[0] == "decltype":
        return True

    index = 0
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", words[index]):
        return False

    index += 1
    while index + 1 < len(words) and words[index] == "::":
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", words[index + 1]):
            return False

        index += 2

    if index < len(words) and words[index] == "<":
        depth = 0
        while index < len(words):
            depth += words[index] == "<"
            depth -= words[index] == ">"
            index += 1
            if depth == 0:
                break

    while index < len(words) and words[index] in {
        "*",
        "&",
        "&&",
        "const",
        "volatile",
    }:
        index += 1

    return index < len(words) and (
        re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", words[index]) is not None
    )


def executable_scope(tokens, brace, parentheses):
    if brace == 0:
        return False

    previous = tokens[brace - 1][0]
    if previous in {"else", "try", "do"} or previous == "]":
        return True

    if previous == ")":
        opening = parentheses.get(brace - 1)
        return opening is not None and (
            opening == 0 or tokens[opening - 1][0] != "requires"
        )

    return executable_signature(tokens, brace, parentheses)


def paragraph_violations(analysis):
    """Locate paragraphs that need a new lexical boundary.

    An empty line begins the next paragraph in the same lexical scope.
    """
    source, code = analysis.source, analysis.code
    tokens = analysis.tokens
    braces = analysis.delimiters["{"]
    parentheses = analysis.delimiters["("]
    brackets = analysis.delimiters["["]
    violations = []
    for opening in sorted(index for index in braces if index < braces[index]):
        closing = braces[opening]
        if not executable_scope(tokens, opening, parentheses):
            continue

        before = tokens[opening - 1][0] if opening else ""
        if before == ")":
            parenthesis = parentheses.get(opening - 1)
            if (
                parenthesis is not None
                and parenthesis
                and tokens[parenthesis - 1][0] == "switch"
            ):
                continue

        entities = []
        start = opening + 1
        index = start
        while index < closing:
            token = tokens[index][0]
            if token == "(":
                index = parentheses.get(index, index) + 1
                continue

            if token == "[":
                index = brackets.get(index, index) + 1
                continue

            if token == "{":
                end = braces.get(index)
                if end is None:
                    break

                prefix = tokens[start:index]
                if not prefix or first_word(prefix) in CONTROL:
                    head = first_word(prefix)
                    if (
                        head in {"else", "catch"}
                        and entities
                        and entities[-1][0] == "block"
                    ):
                        entities[-1] = (
                            entities[-1][0],
                            entities[-1][1],
                            tokens[end][2],
                            entities[-1][3],
                        )
                    else:
                        entities.append(
                            (
                                "block",
                                tokens[start][1] if prefix else tokens[index][1],
                                tokens[end][2],
                                head,
                            )
                        )

                    start = end + 1

                index = end + 1
                continue

            if token == ";":
                entity = tokens[start:index]
                if entity:
                    head = first_word(entity)
                    kind = (
                        "block"
                        if head in CONTROL
                        else "declaration" if declaration(entity) else "statement"
                    )

                    if head == "while" and entities and entities[-1][3] == "do":
                        entities[-1] = (
                            entities[-1][0],
                            entities[-1][1],
                            tokens[index][2],
                            entities[-1][3],
                        )
                    else:
                        entities.append((kind, entity[0][1], tokens[index][2], head))

                start = index + 1

            index += 1

        state = -1
        previous_end = tokens[opening][2]
        ranks = {"declaration": 0, "statement": 1, "block": 2}
        for kind, start_offset, end_offset, _ in entities:
            if re.search(r"\n[ \t]*\n", source[previous_end:start_offset]):
                state = -1

            rank = ranks[kind]
            if state == ranks["block"] or rank < state:
                violations.append(start_offset)

                state = rank
            else:
                state = max(state, rank)

            previous_end = end_offset

    return violations


def paragraph_errors(path, analysis):
    """Advance each paragraph from declarations to statements to one block."""
    return [
        f"{path}:{line_at(analysis.source, offset)}: lexical paragraphs progress through declarations, statements and one control block"
        for offset in analysis.paragraphs
    ]


def multiline_brace_violations(analysis):
    """Separate a multiline braced entity from the source entity after it."""
    source, code = analysis.source, analysis.code
    tokens = analysis.tokens
    braces = analysis.delimiters["{"]
    parentheses = analysis.delimiters["("]
    violations = []
    for opening in sorted(index for index in braces if index < braces[index]):
        closing = braces[opening]
        previous = tokens[opening - 1][0] if opening else ""
        preceding_parenthesis = parentheses.get(opening - 1)
        requires_expression = (
            previous == ")"
            and preceding_parenthesis is not None
            and preceding_parenthesis > 0
            and tokens[preceding_parenthesis - 1][0] == "requires"
        )

        if (
            requires_expression
            or source.find(
                "\n",
                tokens[opening][2],
                tokens[closing][1],
            )
            < 0
        ):
            continue

        closing_end = tokens[closing][2]
        current_end = source.find("\n", closing_end)
        if current_end < 0:
            continue

        suffix = code[closing_end:current_end].strip()
        if re.match(r"^(?:else|catch|while)\b", suffix):
            continue

        next_start = current_end + 1
        next_end = source.find("\n", next_start)
        next_end = len(source) if next_end < 0 else next_end
        following_source = source[next_start:next_end].strip()
        following_code = code[next_start:next_end].strip()
        if not following_source or re.match(
            r"^(?:}|else\b|catch\b|while\b)", following_code
        ):
            continue

        violations.append(next_start)

    return violations


def multiline_brace_errors(path, analysis):
    """Keep each multiline braced entity in its own source paragraph."""
    return [
        f"{path}:{line_at(analysis.source, offset)}: multiline braced entities end with an empty line before the next source entity"
        for offset in analysis.multiline_braces
    ]


def line_starts(source):
    starts = [0]
    for match in re.finditer("\n", source):
        starts.append(match.end())

    return starts


def canonicalize_source(path, root, project):
    """Apply mechanical source rewrites before Clang formats the result."""
    source = path.read_text(encoding="utf-8")
    analysis = SourceAnalysis(canonicalize_header(source))
    canonical = canonicalize_types(analysis)
    if canonical != analysis.source:
        analysis = SourceAnalysis(canonical)

    if not approved_file(path, root, project, APPROVED_STANDARD_INTEGER_FILES):
        canonical = remove_standard_integer_headers(canonical, analysis.code)

    if canonical != analysis.source:
        analysis = SourceAnalysis(canonical)

    while True:
        expanded = expand_aliases(path, analysis)
        if expanded == analysis.source:
            break
        analysis = SourceAnalysis(expanded)
    canonical = parenthesize_initializers(path, analysis)
    if canonical != analysis.source:
        analysis = SourceAnalysis(canonical)

    if canonical != source:
        path.write_text(canonical, encoding="utf-8", newline="\n")

    return analysis


def format_source(path, analysis):
    """Insert lexical paragraph boundaries and return the repaired source scan."""
    source = path.read_text(encoding="utf-8")
    if source != analysis.source:
        analysis = SourceAnalysis(source)

    starts = line_starts(source)
    insertions = {
        starts[line] for _, line, _ in analysis.preprocessor if line < len(starts)
    }

    insertions.update(
        source.rfind("\n", 0, offset) + 1 for offset in analysis.paragraphs
    )

    insertions.update(analysis.multiline_braces)
    for offset in sorted(insertions, reverse=True):
        source = source[:offset] + "\n" + source[offset:]

    if insertions:
        path.write_text(source, encoding="utf-8", newline="\n")

        analysis = SourceAnalysis(source)

    return analysis


def source_errors(
    path,
    root,
    project,
    analysis,
):
    source, code = analysis.source, analysis.code
    return (
        header_errors(path, source)
        + private_header_errors(path, source, code)
        + c_header_api_errors(path, source, code)
        + header_identity_errors(path, root, source, code)
        + namespace_errors(path, source, code)
        + implementation_header_errors(path, root, source)
        + platform_header_errors(path, source, code)
        + system_include_errors(
            path,
            source,
            code,
            APPROVED_CPP_HEADERS.get(
                (project, path.relative_to(root).as_posix()),
                (),
            ),
            allow_cpp = native_formatter_file(path, root, project),
        )
        + declaration_errors(path, root, project, source, code)
        + alias_errors(path, analysis)
        + initializer_errors(path, analysis)
        + condition_errors(path, analysis)
        + unsafe_token_errors(path, analysis)
        + lambda_errors(path, analysis)
        + trailing_return_errors(path, analysis)
        + raw_allocation_errors(path, root, project, analysis)
        + raw_memory_errors(path, root, project, analysis)
        + flexible_type_errors(path, root, project, analysis)
        + standard_integer_errors(path, root, project, source, code)
        + preprocessor_errors(path, analysis)
        + paragraph_errors(path, analysis)
        + multiline_brace_errors(path, analysis)
    )
