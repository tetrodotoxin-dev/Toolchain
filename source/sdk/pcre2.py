# Copyright (c) 2023-present Matt Kaes and contributors

"""Build the native comment matcher's static library in its shared installation."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import shutil
import subprocess


def build(source, destination, compiler, sdk, system, resource):
    source = Path(source)
    destination = Path(destination)
    compiler = Path(compiler)
    sdk = Path(sdk)
    sources = source / "src"
    for template, output in (
        ("config.h.generic", "config.h"),
        ("pcre2.h.generic", "pcre2.h"),
        ("pcre2_chartables.c.dist", "pcre2_chartables.c"),
    ):
        shutil.copyfile(sources / template, sources / output)
    cmake = (source / "CMakeLists.txt").read_text(encoding="utf-8")
    manifest = re.search(r"set\(\s+PCRE2_SOURCES\s+(.*?)\n\)", cmake, re.S)
    names = [
        *re.findall(r"src/(pcre2_\w+\.c)", manifest.group(1)),
        "pcre2_chartables.c",
    ]
    objects = source / "objects"
    objects.mkdir()
    definitions = [
        "HAVE_CONFIG_H",
        "PCRE2_STATIC",
        "PCRE2_CODE_UNIT_WIDTH=8",
        "SUPPORT_PCRE2_8",
        "SUPPORT_JIT",
        "SUPPORT_UNICODE",
        "HAVE_STDLIB_H",
        "HAVE_STDINT_H",
        "HAVE_STRING_H",
        "HAVE_LIMITS_H",
        "HAVE_INTTYPES_H",
        "HAVE_ASSERT_H",
        "HAVE_SYS_TYPES_H",
        "HAVE_MEMMOVE",
    ]
    windows = system == "windows"
    executable = compiler / ("bin/clang-cl.exe" if windows else "bin/clang")
    if windows:
        flags = [
            "/nologo",
            "/O2",
            "/MT",
            "/c",
            "/X",
            "/D_AMD64_=1",
            "/D_CRT_SECURE_NO_WARNINGS",
        ]
        flags += ["/D" + definition for definition in definitions]
        flags += ["/I" + str(sources)]
        flags += ["/clang:-ivfsoverlay", "/clang:" + str(sdk / "case.yaml")]
        flags += ["/imsvc" + str(compiler / "lib/clang" / resource / "include")]
        flags += [
            "/imsvc" + str(sdk / "include" / name)
            for name in ("crt", "ucrt", "shared", "um")
        ]
    else:
        flags = [
            "-O3",
            "-fPIC",
            "-c",
            "--sysroot=" + str(sdk),
            "-I" + str(sources),
            "-D_GNU_SOURCE",
        ]
        flags += ["-D" + definition for definition in definitions]
        flags += ["-DHAVE_SYS_MMAN_H", "-DHAVE_UNISTD_H", "-DHAVE_MMAP"]
        flags += ["-isystem", str(sdk / "usr/include/x86_64-linux-gnu")]

    def compile_source(name):
        output = objects / (Path(name).stem + (".obj" if windows else ".o"))
        arguments = ["/Fo" + str(output)] if windows else ["-o", str(output)]
        result = subprocess.run(
            [str(executable), *flags, str(sources / name), *arguments],
            capture_output=True,
            text=True,
        )
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)
        return output

    with ThreadPoolExecutor() as workers:
        compiled = list(workers.map(compile_source, names))
    library = destination / (
        "lib/pcre2-8-static.lib" if windows else "lib/libpcre2-8.a"
    )
    library.parent.mkdir(parents=True)
    archive = compiler / ("bin/llvm-lib.exe" if windows else "bin/llvm-ar")
    arguments = ["/OUT:" + str(library)] if windows else ["rcs", str(library)]
    subprocess.run([str(archive), *arguments, *map(str, compiled)], check=True)
    include = destination / "include"
    include.mkdir()
    shutil.copyfile(sources / "pcre2.h", include / "pcre2.h")
    shutil.copyfile(source / "LICENCE.md", destination / "LICENCE.md")
    shutil.copyfile(source / "deps/sljit/LICENSE", destination / "SLJIT-LICENSE")
