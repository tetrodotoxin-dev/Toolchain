# Copyright (c) 2023-present Matt Kaes and contributors

"""Observe fixed project source paths through an independent Bazel consumer."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import tarfile


def verify(toolchain):
    version = toolchain.name.removeprefix("toolchain-").removesuffix(
        "-source.tar.gz"
    )
    digest = hashlib.sha256(toolchain.read_bytes()).hexdigest()
    with tarfile.open(toolchain, "r:gz") as archive:
        bootstrap = archive.extractfile("source/bazel/bootstrap.MODULE.bazel").read().decode()
    bootstrap = bootstrap.replace("@TOOLCHAIN_VERSION@", version).replace("@TOOLCHAIN_SHA256@", digest)
    remote = f"https://github.com/tetrodotoxin-dev/Toolchain/releases/download/v{version}/toolchain-{version}-source.tar.gz"
    bootstrap = bootstrap.replace(remote, toolchain.as_uri())
    declarations = (
        'load("@tetro_toolchain//:defs.bzl", '
        '"binary", "component", "project")\n'
        'component(name = "core")\n'
        'binary(name = "app", deps = [":core"])\n'
        'project(components = [":core"])\n'
    )
    inputs = {
        "source/layout/core/value.cpp",
        "source/layout/core/value.hpp",
        "source/layout/app/main.cpp",
        "source/layout/app/detail.hpp",
        "validation/tests/check.cpp",
        "validation/benchmarks/check.cpp",
        "validation/data/value.cpp",
        "outside.cpp",
        "outside.hpp",
    }

    with tempfile.TemporaryDirectory(prefix="toolchain-project-") as temporary:
        root = Path(temporary)
        workspace = root / "consumer"
        workspace.mkdir()
        (workspace / "MODULE.bazel").write_text(bootstrap, encoding="utf-8", newline="\n")
        (workspace / "TETRO.project").write_text(
            json.dumps({"name": "layout", "version": "1.0", "dependencies": {}}),
            encoding="utf-8",
        )
        for name in inputs:
            path = workspace / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("\n", encoding="utf-8", newline="\n")

        build = workspace / "BUILD"
        build.write_text(declarations, encoding="utf-8", newline="\n")
        command = [
            "bazel",
            "--output_base=" + str(root / "bazel"),
            "--noworkspace_rc",
        ]
        try:
            for target, expected in {
                "core": {
                    "source/layout/core/value.cpp",
                    "source/layout/core/value.hpp",
                },
                "_core_shared": {
                    "source/layout/core/value.cpp",
                    "source/layout/core/value.hpp",
                },
                "app": {
                    "source/layout/app/main.cpp",
                    "source/layout/app/detail.hpp",
                },
                "tests": {"validation/tests/check.cpp"},
                "benchmarks": {"validation/benchmarks/check.cpp"},
            }.items():
                query = f"labels(srcs, //:{target})"
                if target in ["core", "_core_shared"]:
                    query += f" union labels(hdrs, //:{target})"

                output = subprocess.check_output(
                    command + ["query", query], cwd=workspace, text=True
                )
                assert set(output.splitlines()) == {
                    "//:" + name for name in expected
                }, output

            for target in ["tests", "benchmarks"]:
                output = subprocess.check_output(
                    command + ["query", f"labels(data, //:{target})"],
                    cwd=workspace,
                    text=True,
                )
                assert output.splitlines() == ["//:validation/data/value.cpp"], output

            for declaration, attribute in [
                ('component(name = "escape", srcs = ["outside.cpp"])', "srcs"),
                ('component(name = "escape", hdrs = ["outside.hpp"])', "hdrs"),
                ('component(name = "escape", textual_hdrs = ["outside.hpp"])', "textual_hdrs"),
                ('binary(name = "escape", srcs = ["outside.cpp"])', "srcs"),
            ]:
                build.write_text(
                    declarations + declaration + "\n", encoding="utf-8", newline="\n"
                )
                result = subprocess.run(
                    command + ["query", "//:escape"],
                    cwd=workspace,
                    capture_output=True,
                    text=True,
                )
                assert result.returncode != 0, result.stdout
                assert (
                    attribute in result.stderr and "multiple" in result.stderr
                ), result.stderr
        finally:
            subprocess.run(command + ["shutdown"], cwd=workspace, check=True)

    print("Project and validation paths are fixed; file-list overrides were rejected.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve())
