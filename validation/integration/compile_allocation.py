# Copyright (c) 2023-present Matt Kaes and contributors

"""Check constant allocation and Count's compile-time constraints."""

from pathlib import Path
import subprocess
import sys
import tempfile


def compile_source(compiler, include, source, c=False):
    with tempfile.TemporaryDirectory(prefix="compile-allocation-") as temporary:
        path = Path(temporary) / ("probe.c" if c else "probe.cpp")
        path.write_text(source)
        return subprocess.run(
            [
                compiler,
                "-x",
                "c" if c else "c++",
                "-std=c17" if c else "-std=c++2c",
                "-fsyntax-only",
                "-I",
                str(include),
                str(path),
            ],
            capture_output=True,
            text=True,
        )


if __name__ == "__main__":
    compiler = sys.argv[1]
    include = Path("source").resolve()
    c_abi = compile_source(
        compiler,
        include,
        '#include "toolchain/toolchain.h"\n'
        '_Static_assert(__builtin_types_compatible_p(Count, U64), "U64 transport");\n'
        "Count count_roundtrip(Count value) { return value; }\n",
        c=True,
    )

    assert c_abi.returncode == 0, c_abi.stderr

    valid = compile_source(
        compiler,
        include,
        '#include "toolchain/compile/allocation.hpp"\n'
        "using namespace Toolchain::Compile;\n"
        "static_assert(!__is_same(Count, U64));\n"
        "static_assert(__is_convertible(Count, U64));\n"
        "static_assert(!__is_convertible(U64, Count));\n"
        "static_assert(!__is_constructible(Count, R64));\n"
        "static_assert(Count() == 0);\n"
        "static_assert(Count((U64(1) << 61) - 1) == (U64(1) << 61) - 1);\n"
        "C_LINKAGE auto count_roundtrip(U64 value) -> U64 { return Count(value); }\n"
        "static_assert([] {\n"
        "  Allocation<S32> values(Count(2));\n"
        "  values.get_data()[1] = 42;\n"
        "  return values.get_capacity() == 2 && values.get_data()[1] == 42;\n"
        "}());\n",
    )

    assert valid.returncode == 0, valid.stderr

    runtime = compile_source(
        compiler,
        include,
        '#include "toolchain/compile/allocation.hpp"\n'
        "using namespace Toolchain::Compile;\n"
        "auto allocate_at_runtime() -> void {\n"
        "  Allocation<S32> values(Count(2));\n"
        "}\n",
    )

    assert runtime.returncode != 0, runtime.stderr
    assert "constant expression" in runtime.stderr, runtime.stderr

    for value in ("-1", "U64(1) << 61"):
        invalid = compile_source(
            compiler,
            include,
            '#include "toolchain/toolchain.hpp"\n'
            f"auto invalid_count() -> Count {{ return Count({value}); }}\n",
        )

        assert invalid.returncode != 0, invalid.stderr
        assert "requires an integer in [0, 2^61)" in invalid.stderr, invalid.stderr

    computed = compile_source(
        compiler,
        include,
        '#include "toolchain/toolchain.hpp"\n'
        "constexpr auto make_count(U64 value) -> Count { return Count(value); }\n"
        "constexpr auto invalid = make_count(U64(1) << 61);\n",
    )

    assert computed.returncode != 0, computed.stderr
    assert "constant expression" in computed.stderr, computed.stderr

    bypass = compile_source(
        compiler,
        include,
        '#include "toolchain/memory/lifetime.hpp"\n'
        "using namespace Toolchain::Memory;\n"
        "auto bypass_source_policy() -> S32* {\n"
        "  return Lifetime::allocate_object<S32>();\n"
        "}\n",
    )

    assert bypass.returncode != 0, bypass.stderr
    assert "no member named 'allocate_object'" in bypass.stderr, bypass.stderr
