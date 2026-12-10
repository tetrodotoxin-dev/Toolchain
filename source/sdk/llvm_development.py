# Copyright (c) 2023-present Matt Kaes and contributors

"""Extract the LLVM interfaces used to build Toolchain's native source tool."""

from pathlib import Path
import shutil
import tarfile


def selected(parts, system):
    """Keep compiler interfaces and static libraries in the shared installation."""
    if not parts or any(part in ("", ".", "..") for part in parts):
        return False
    if parts[0] == "include" and len(parts) > 2:
        return parts[1] in ("clang", "clang-tidy", "clang-c", "llvm", "llvm-c")
    if parts[0] != "lib" or len(parts) != 2:
        return False
    if system == "linux":
        return parts[1].startswith(("libLLVM", "libclang")) and parts[1].endswith(".a")
    return parts[1].endswith(".lib" if system == "windows" else ".a")


def extract(archive, destination, asset, system):
    """Install selected members from one checksum-verified LLVM release archive."""
    prefix = asset.removesuffix(".tar.xz") + "/"
    libraries = []
    with tarfile.open(archive, "r:xz") as source:
        for member in source:
            if not member.isfile() or not member.name.startswith(prefix):
                continue
            parts = member.name[len(prefix) :].split("/")
            if not selected(parts, system):
                continue
            output = destination.joinpath(*parts)
            output.parent.mkdir(parents=True, exist_ok=True)
            with source.extractfile(member) as stream, output.open("wb") as target:
                shutil.copyfileobj(stream, target)
            if parts[0] == "lib":
                libraries.append(parts[1])
    (destination / "libraries.txt").write_text(
        "\n".join(sorted(libraries)) + "\n", encoding="utf-8"
    )


def required(system):
    suffix = ".lib" if system == "windows" else ".a"
    prefix = "" if system == "windows" else "lib"
    files = [
        Path("libraries.txt"),
        Path("include/clang/Tooling/Tooling.h"),
        Path("include/clang/Tooling/Transformer/RewriteRule.h"),
        Path("include/clang-tidy/utils/TransformerClangTidyCheck.h"),
        Path("include/llvm/Support/CommandLine.h"),
        Path("lib") / (prefix + "clangTooling" + suffix),
        Path("lib") / (prefix + "clangTransformer" + suffix),
        Path("lib") / (prefix + "clangFormat" + suffix),
    ]
    if system == "linux":
        files.extend(Path("lib") / name for name in ("libz.a", "libzstd.a"))
        files.extend(Path("licenses") / name for name in ("Zlib.txt", "Zstd.txt"))
    return files
