# Copyright (c) 2023-present Matt Kaes and contributors

"""Observe fixed project source paths through an independent Bazel consumer."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tarfile
import zipfile


def write(workspace, name, content):
    path = workspace / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def verify_abi(workspace, command, bootstrap):
    print("Building the component ABI fixture and its SDK archives.", flush=True)
    write(workspace, "LICENSE", "Toolchain validation fixture\n")
    write(workspace, "source/layout/core/value.hpp", """\
#pragma once
#include "toolchain/toolchain.hpp"
EXPORTED(LAYOUT) auto increment(S32 value) -> S32;
""")
    write(workspace, "source/layout/core/value.cpp", """\
#include "layout/core/value.hpp"
auto increment(S32 value) -> S32 { return value + 1; }
""")
    write(workspace, "source/layout/internal/detail.hpp", """\
#pragma once

#include "toolchain/toolchain.hpp"

namespace Layout::Internal {
inline constexpr S32 initial_value = 1;
}
""")
    write(workspace, "source/layout/outer/value.hpp", """\
// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include "layout/internal/detail.hpp"

namespace Layout::Outer {
// Value begins at the initial value selected by the Internal component.
class Value {
 public:
  S32 value = Internal::initial_value;
};
}  // namespace Layout::Outer
""")
    write(workspace, "source/layout/core/abi/value.h", """\
#pragma once
#include "toolchain/toolchain.h"
C_LINKAGE EXPORTED(LAYOUT) S32 layout_increment(S32 value);
""")
    write(workspace, "source/layout/core/abi/value.cpp", """\
#include "layout/core/abi/value.h"
#include "layout/core/value.hpp"
#include "private.hpp"
auto layout_increment(S32 value) -> S32 { return increment(abi_input(value)); }
""")
    write(workspace, "source/layout/core/abi/private.hpp", """\
#pragma once
constexpr auto abi_input(S32 value) -> S32 { return value; }
""")
    write(workspace, "source/layout/outer/abi/outer.h", """\
#pragma once
#include "layout/core/abi/value.h"
typedef struct layout_view_u32 {
  const U32* data;
  U64 size;
} layout_view_u32;
C_LINKAGE EXPORTED(LAYOUT) S32 layout_twice(S32 value);
C_LINKAGE EXPORTED(LAYOUT) U32 layout_first(layout_view_u32 view);
""")
    write(workspace, "source/layout/outer/abi/outer.c", """\
#include "layout/outer/abi/outer.h"
S32 layout_twice(S32 value) { return layout_increment(layout_increment(value)); }
U32 layout_first(layout_view_u32 view) { return view.size ? view.data[0] : 0; }
""")
    write(workspace, "validation/tests/check.cpp", """\
#include "layout/outer/abi/outer.h"
auto main() -> S32 {
  const U32 value = 42;
  return layout_twice(40) == 42 && layout_first(layout_view_u32(&value, 1)) == value ? 0 : 1;
}
""")

    run(command, workspace, "build", "-c", "opt", ":_sdk_archives")
    for target in [":tests", ":tests_web"]:
        run(command, workspace, "run", "-c", "opt", target)

    run(command, workspace, "build", "-c", "opt", ":_format_commands")
    output = Path(run(command, workspace, "info", "-c", "opt", "bazel-bin").strip())
    database = json.loads((output / "_format_commands/compile_commands.json").read_text(encoding="utf-8"))
    adapter_includes = [
        [arg.replace("\\", "/").rsplit("/", 1)[-1] for arg in entry["arguments"] if "_virtual_includes" in arg]
        for entry in database
        if entry["file"].replace("\\", "/").endswith("/core/abi/value.cpp")
    ]
    assert adapter_includes and all(
        "core" in includes or "_core_shared" in includes for includes in adapter_includes
    ), adapter_includes

    commands_by_file = {}
    for entry in database:
        commands_by_file.setdefault(entry["file"].replace("\\", "/"), []).append(entry)

    for header, owner in [
        ("source/layout/internal/detail.hpp", "internal"),
        ("source/layout/core/abi/value.h", "core_abi"),
        ("source/layout/core/abi/private.hpp", "core_abi"),
        ("source/layout/outer/value.hpp", "outer"),
    ]:
        entries = commands_by_file.get(header, [])
        assert entries, header
        for entry in entries:
            includes = {
                arg.replace("\\", "/").rsplit("/", 1)[-1]
                for arg in entry["arguments"]
                if "_virtual_includes" in arg
            }
            assert includes & {owner, f"_{owner}_shared"}, (header, includes)

    header = "source/layout/outer/value.hpp"
    result = run(command, workspace, "run", "-c", "opt", ":format", "--", "--dry-run", header)
    assert "0 differ, 0 findings" in result, result

    mirror = workspace.parent / "releases"
    release = mirror / "github.com/example/layout/1.0"
    release.mkdir(parents=True)
    shutil.copyfile(workspace / "TETRO.project", release / "TETRO.project")
    manifest = output / "layout-1.0-sha256.txt"
    shutil.copyfile(manifest, release / manifest.name)
    for record in manifest.read_text(encoding="utf-8").splitlines():
        checksum, name = record.split()
        archive = output / name
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == checksum, name
        shutil.copyfile(archive, release / name)
        with zipfile.ZipFile(archive) as package:
            if name.endswith("-headers.zip"):
                assert "include/layout/core/abi/value.h" in package.namelist()
                assert "include/layout/core/abi/private.hpp" not in package.namelist()
                continue

            metadata = json.loads(package.read("sdk.json"))["components"]
            assert set(metadata) == {"core", "outer", "internal", "core_abi", "outer_abi"}
            assert metadata["outer"]["dependencies"] == ["core", "internal"]
            assert metadata["outer_abi"]["dependencies"] == ["core_abi"]
            assert "layout/core/value.hpp" in metadata["core"]["headers"]
            assert "layout/core/value.hpp" not in metadata["core_abi"]["headers"]
            assert "layout/core/abi/value.h" not in metadata["core"]["headers"]
            assert "layout/core/abi/private.hpp" not in metadata["core_abi"]["headers"]

    consumer = workspace.parent / "imported"
    consumer.mkdir()
    write(consumer, "MODULE.bazel", bootstrap)
    write(consumer, "TETRO.project", json.dumps({
        "name": "imported", "version": "1.0",
        "dependencies": {"github.com": {"example": {"layout": "1.0"}}},
    }))
    write(consumer, "native.cpp", """\
#include "layout/core/value.hpp"
#if __has_include("layout/core/abi/value.h")
#error Native component exposes its ABI header
#endif
auto main() -> S32 { return increment(41) == 42 ? 0 : 1; }
""")
    write(consumer, "abi.c", """\
#include "layout/outer/abi/outer.h"
#if __has_include("layout/core/value.hpp")
#error ABI exposes its native implementation header
#endif
S32 main(void) {
  const U32 value = 42;
  const layout_view_u32 view = {&value, 1};
  return layout_twice(40) == 42 && layout_first(view) == value ? 0 : 1;
}
""")
    write(consumer, "combined.cpp", """\
#include "layout/core/abi/value.h"
#include "layout/core/value.hpp"
auto main() -> S32 { return layout_increment(41) == increment(41) ? 0 : 1; }
""")
    write(consumer, "source/imported/bridge/abi/api.h", """\
#pragma once
#include "layout/outer/abi/outer.h"
C_LINKAGE EXPORTED(IMPORTED) S32 imported_value(void);
""")
    write(consumer, "source/imported/bridge/abi/api.c", """\
#include "imported/bridge/abi/api.h"
S32 imported_value(void) { return layout_twice(40); }
""")
    write(consumer, "bridge.c", """\
#include "imported/bridge/abi/api.h"
S32 main(void) { return imported_value() == 42 ? 0 : 1; }
""")
    consumer_command = [command[0], "--output_base=" + str(workspace.parent / "imported-bazel"), *command[2:]]
    flags = ("-c", "opt", "--repo_env=TETRO_PACKAGE_MIRROR=" + mirror.as_uri())
    try:
        declarations = ['load("@tetro_toolchain//:defs.bzl", "cc_binary", "component")']
        targets = []
        for linkage, prefix in [("shared", "@packages//layout"), ("static", "@packages//layout/static")]:
            for program, extension, components in [
                ("native", "cpp", ["core"]),
                ("abi", "c", ["outer_abi"]),
                ("combined", "cpp", ["core", "core_abi"]),
            ]:
                name = program + "_" + linkage
                deps = [prefix + ":" + component for component in components]
                declarations.append(f'cc_binary(name = "{name}", srcs = ["{program}.{extension}"], deps = {json.dumps(deps)})')
                targets.append(":" + name)

        declarations += [
            'component(name = "bridge", deps = ["@packages//layout/static:outer", "@packages//layout/static:internal"])',
            'cc_binary(name = "bridge_consumer", srcs = ["bridge.c"], deps = [":bridge_abi"])',
        ]
        targets.append(":bridge_consumer")
        write(consumer, "BUILD", "\n".join(declarations) + "\n")
        for target in targets:
            run(consumer_command, consumer, "run", *flags, target)
    finally:
        run(consumer_command, consumer, "shutdown")

    print("Automatic ABI targets, SDK header scopes and static/shared consumers passed.", flush=True)

    write(workspace, "source/layout/core/fused.h", "\n")
    rejected = subprocess.run(
        command + ["query", "//:core"], cwd=workspace, capture_output=True, text=True,
    )
    assert rejected.returncode and "Move C headers into the ABI directory" in rejected.stderr, rejected.stderr


def run(command, workspace, *arguments):
    result = subprocess.run(
        command + list(arguments), cwd=workspace, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)

    return result.stdout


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
        'component(name = "internal")\n'
        'component(name = "outer", deps = [":core", ":internal"])\n'
        'binary(name = "app", deps = [":core"])\n'
        'project(components = [":core", ":internal", ":outer"])\n'
    )
    inputs = {
        "source/layout/core/value.cpp",
        "source/layout/core/value.hpp",
        "source/layout/core/abi/value.h",
        "source/layout/core/abi/value.cpp",
        "source/layout/internal/detail.hpp",
        "source/layout/outer/abi/outer.h",
        "source/layout/outer/abi/outer.c",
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
                "core_abi": {
                    "source/layout/core/abi/value.cpp",
                    "source/layout/core/abi/value.h",
                },
                "_core_abi_shared": {
                    "source/layout/core/abi/value.cpp",
                    "source/layout/core/abi/value.h",
                },
                "app": {
                    "source/layout/app/main.cpp",
                    "source/layout/app/detail.hpp",
                },
                "tests": {"validation/tests/check.cpp"},
                "benchmarks": {"validation/benchmarks/check.cpp"},
            }.items():
                query = f"labels(srcs, //:{target})"
                if target in ["core", "_core_shared", "core_abi", "_core_abi_shared"]:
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

            write(workspace, "BUILD", declarations + 'component(name = "escape", deps = [":core_abi"])\n')
            rejected = subprocess.run(
                command + ["query", "//:escape"], cwd=workspace, capture_output=True, text=True,
            )
            assert rejected.returncode and "cannot depend directly on an ABI target" in rejected.stderr, rejected.stderr

            write(workspace, "BUILD", declarations)
            verify_abi(workspace, command, bootstrap)
        finally:
            subprocess.run(command + ["shutdown"], cwd=workspace, check=True)

    print("Project and validation paths are fixed; file-list overrides were rejected.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve())
