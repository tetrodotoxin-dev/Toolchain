# Copyright (c) 2023-present Matt Kaes and contributors

"""Keep generated compiler settings valid when Bazel relocates an LLVM cache."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


FIXTURE = '''def _distribution(ctx):
    ctx.symlink(ctx.attr.root, "llvm")
    ctx.file("BUILD.bazel", "")

distribution = repository_rule(
    implementation = _distribution,
    attrs = {"root": attr.string(mandatory = True)},
)

def _python(ctx):
    ctx.symlink(
        ctx.attr.executable,
        "python.exe" if "windows" in ctx.os.name.lower() else "python",
    )
    ctx.file("BUILD.bazel", "")

python = repository_rule(
    implementation = _python,
    attrs = {"executable": attr.string(mandatory = True)},
)

def _settings(ctx):
    output = ctx.actions.declare_file("settings.json")
    ctx.actions.write(output, ctx.attr.content)
    return [DefaultInfo(files = depset([output]))]

settings = rule(
    implementation = _settings,
    attrs = {"content": attr.string(mandatory = True)},
)
'''

BUILD = '''load("@host_tools//:settings.bzl", "CXX", "RESOURCE_INCLUDE")
load(":fixture.bzl", "settings")

settings(
    name = "settings",
    content = json.encode({"compiler": CXX, "include": RESOURCE_INCLUDE}),
)
'''

SOURCE = '''#include <stddef.h>
#include <immintrin.h>
static_assert(alignof(__m256i_u) == 1);
__m256i load(const void* source) {
  return _mm256_loadu_si256(static_cast<const __m256i_u*>(source));
}
'''


def link_file(source, destination):
    # Hard links keep the relocation fixture small. Cross-device temporary
    # directories still work by copying the same immutable input files.
    try:
        os.link(Path(source).resolve(), destination)
    except OSError:
        shutil.copy2(source, destination)
    return destination


def copy_tools(source, destination):
    binary = destination / "bin"
    binary.mkdir(parents=True)
    compiler = "clang++.exe" if os.name == "nt" else "clang++"
    # Only Clang runs in this fixture. Other programs are existence checks,
    # so placeholders avoid copying the multicall executable for every alias.
    for path in (source / "bin").iterdir():
        if not path.is_file():
            continue
        if path.name == compiler or path.suffix.lower() == ".dll":
            shutil.copy2(path, binary / path.name)
        else:
            (binary / path.name).touch()
    library = destination / "lib"
    library.mkdir()
    for path in (source / "lib").glob("*.so*"):
        if path.is_file():
            link_file(path, library / path.name)


@contextmanager
def fixture_directory(output):
    temporary = tempfile.TemporaryDirectory(prefix="llvm-", dir=output)
    try:
        yield Path(temporary.name).resolve()
    finally:
        # Windows can retain an executable mapping briefly after its process
        # exits. Retry cleanup without leaving another compiler copy behind.
        for attempt in range(10):
            try:
                temporary.cleanup()
                break
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.1)


def verify(compiler):
    repository = Path.cwd()
    resource = Path(
        subprocess.check_output(
            [str(compiler), "-print-resource-dir"], text=True, encoding="utf-8"
        ).strip()
    )
    output = repository / ".bin"
    output.mkdir(exist_ok=True)
    with fixture_directory(output) as root:
        assert root.is_relative_to(output.resolve())
        first = root / "cache/first"
        second = root / "cache/second"
        copy_tools(compiler.parent.parent, first)
        shutil.copytree(
            resource, first / "lib/clang" / resource.name, copy_function=link_file
        )

        workspace = root / "workspace"
        sources = workspace / "source/bazel"
        sources.mkdir(parents=True)
        (sources / "BUILD").write_text(
            'exports_files(glob(["**"]))\n', encoding="utf-8"
        )
        for name in [
            "repository.bzl", "distribution.bzl", "settings.bzl.tpl", "tools.build"
        ]:
            destination = sources / "toolchains/host" / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(
                repository / "source/bazel/toolchains/host" / name, destination
            )
        (workspace / "fixture.bzl").write_text(FIXTURE, encoding="utf-8")
        (workspace / "BUILD").write_text(BUILD, encoding="utf-8")
        source = workspace / "intrinsics.cpp"
        source.write_text(SOURCE, encoding="utf-8")
        command = [
            "bazel", "--output_base=" + str(root / "bazel"), "--noworkspace_rc"
        ]

        def build(distribution, error=None):
            distribution_path = json.dumps(distribution.as_posix())
            python_path = json.dumps(Path(sys.executable).as_posix())
            (workspace / "MODULE.bazel").write_text(
                'module(name = "llvm_check")\n'
                'distribution = use_repo_rule("//:fixture.bzl", "distribution")\n'
                f'distribution(name = "llvm_distribution", root = {distribution_path})\n'
                'python = use_repo_rule("//:fixture.bzl", "python")\n'
                f'python(name = "host_python", executable = {python_path})\n'
                'host = use_repo_rule("//source/bazel:toolchains/host/repository.bzl", "host_tools")\n'
                'host(name = "host_tools")\n',
                encoding="utf-8",
            )
            arguments = ["build", "//:settings", "--symlink_prefix=.bin/"]
            if error:
                # Refresh host configuration to test rejection during acquisition.
                arguments.append("--repo_env=TEMP=" + (root / "refresh").as_posix())
            result = subprocess.run(
                command + arguments,
                cwd=workspace,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            if error:
                assert result.returncode != 0 and error in result.stderr, (
                    result.stdout + result.stderr
                )
                return None
            assert result.returncode == 0, result.stdout + result.stderr
            return json.loads(
                (workspace / ".bin/bin/settings.json").read_text(encoding="utf-8")
            )

        try:
            settings = build(first)
            assert Path(settings["include"]).joinpath("immintrin.h").is_file(), settings
            subprocess.run(command + ["shutdown"], cwd=workspace, check=True)
            second.mkdir()
            shutil.copytree(first / "bin", second / "bin", copy_function=link_file)
            (first / "lib").rename(second / "lib")
            relocated = build(second)
            assert settings == relocated, (settings, relocated)
            assert not (first / "lib").exists()

            # Use the original settings after relocation. No Windows SDK can
            # supply substitute intrinsics because this compile is freestanding.
            subprocess.run(
                [
                    settings["compiler"],
                    "-fsyntax-only",
                    "-ffreestanding",
                    "-nostdinc",
                    "-mavx2",
                    "-resource-dir", str(Path(settings["include"]).parent),
                    "-isystem", settings["include"],
                    str(source),
                ],
                cwd=workspace,
                check=True,
            )
            missing = root / "cache/missing"
            copy_tools(compiler.parent.parent, missing)
            build(missing, "LLVM installation is missing builtin header")
        finally:
            subprocess.run(command + ["shutdown"], cwd=workspace, check=True)

    print("LLVM settings survived cache relocation; missing builtin headers were rejected.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
