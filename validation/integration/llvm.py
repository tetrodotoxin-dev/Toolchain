# Copyright (c) 2023-present Matt Kaes and contributors

"""Exercise shared installation reuse and opaque SDK compilation through Bazel."""

from contextlib import contextmanager, redirect_stderr
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from unittest.mock import patch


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


def verify_aliases(root):
    normalize = runpy.run_path("source/sdk/llvm.py")["normalize"]
    directory = root / "aliases/bin"
    directory.mkdir(parents=True)
    first = directory / "first"
    alias = directory / "alias"
    other = directory / "other"
    first.write_bytes(b"program-1")
    alias.write_bytes(b"program-1")
    other.write_bytes(b"program-2")
    normalize(directory.parent)
    assert first.stat().st_ino == alias.stat().st_ino
    assert first.stat().st_ino != other.stat().st_ino
    assert first.read_bytes() == alias.read_bytes() == b"program-1"
    assert other.read_bytes() == b"program-2"
    identities = [path.stat().st_ino for path in (first, alias, other)]
    normalize(directory.parent)
    assert identities == [path.stat().st_ino for path in (first, alias, other)]
    moved = root / "relocated-aliases"
    directory.parent.rename(moved)
    assert (moved / "bin/first").read_bytes() == b"program-1"
    assert (moved / "bin/alias").stat().st_ino == (moved / "bin/first").stat().st_ino

    directory = root / "fallback/bin"
    directory.mkdir(parents=True)
    first = directory / "first"
    alias = directory / "alias"
    first.write_bytes(b"program-1")
    alias.write_bytes(b"program-1")
    warning = io.StringIO()
    with patch("os.link", side_effect=OSError("hard links unavailable")):
        with redirect_stderr(warning):
            normalize(directory.parent)
    assert first.read_bytes() == alias.read_bytes() == b"program-1"
    assert first.stat().st_ino != alias.stat().st_ino
    assert "retained 1 executable copies" in warning.getvalue()


def clone_installation(record, original):
    destination = Path(record["path"])

    images = {}

    def copy(source, target):
        if (
            destination.parent.name == "llvm"
            and Path(source).parent == original / "bin"
        ):
            metadata = Path(source).stat()
            identity = (metadata.st_dev, metadata.st_ino)
            if identity in images:
                os.link(images[identity], target)
            else:
                shutil.copy2(source, target)
                images[identity] = target
            return target
        if "/runtime/" in str(source).replace("\\", "/"):
            return shutil.copyfile(source, target)
        os.link(source, target)
        return target

    shutil.copytree(
        original,
        destination,
        copy_function=copy,
        ignore=lambda directory, names: [
            name
            for name in ("case.yaml", "installation.json", "installation.identity")
            if name in names
        ],
    )
    published = dict(record)
    if (original / "installation.json").is_file():
        published["runtime"] = json.loads(
            (original / "installation.json").read_text()
        ).get("runtime", [])
    (destination / "installation.json").write_text(
        json.dumps(published), encoding="utf-8"
    )
    (destination / "installation.identity").write_text(record["identity"] + "\n")
    return destination


def verify(toolchain):
    repository = Path.cwd()
    sys.path.insert(0, str(repository / "source/sdk"))
    import installation
    import normalize

    global_description = installation.describe(repository / "source/sdk")
    with fixture_directory(repository / ".bin") as root:
        verify_aliases(root)
        source = root / "toolchain"
        with tarfile.open(toolchain) as archive:
            archive.extractall(source, filter="data")
        sdk_source = source / "source/sdk"
        tools = root / "installed"
        with patch.dict(os.environ, {"TETRO_TOOLCHAIN_ROOT": str(tools)}):
            private = installation.describe(sdk_source)
        system = private["system"]
        for name in ("llvm", system):
            clone_installation(
                private["components"][name],
                Path(global_description["components"][name]["path"]),
            )
        sdk = Path(private["components"][system]["path"])
        sdk_header = sdk / (
            "include/ucrt/tetro_sdk_probe.h"
            if os.name == "nt"
            else "usr/include/tetro_sdk_probe.h"
        )
        sdk_header.write_text("#define SDK_VALUE 16\n")
        if os.name == "nt":
            normalize.windows(sdk, sdk.as_posix())
        template = (source / "source/bazel/bootstrap.MODULE.bazel").read_text()
        version = json.loads((source / "TETRO.project").read_text())["version"]
        bootstrap = template.replace("@TOOLCHAIN_VERSION@", version).replace(
            "@TOOLCHAIN_SHA256@", hashlib.sha256(toolchain.read_bytes()).hexdigest()
        )
        remote = f"https://github.com/tetrodotoxin-dev/Toolchain/releases/download/v{version}/toolchain-{version}-source.tar.gz"
        bootstrap = bootstrap.replace(remote, toolchain.as_uri())
        commands = []
        workspaces = []
        options = [
            "--override_module=tetro_toolchain=" + str(source),
            "--repo_env=TETRO_TOOLCHAIN_ROOT=" + str(tools),
            "--symlink_prefix=.bin/",
        ]
        environment = dict(os.environ, TETRO_TOOLCHAIN_ROOT=str(tools))

        def execute(index, arguments, expected=None, error=None):
            result = subprocess.run(
                commands[index] + arguments + options,
                cwd=workspaces[index],
                env=environment,
                capture_output=True,
                text=True,
            )
            if error:
                assert result.returncode and error in result.stderr, (
                    result.stdout + result.stderr
                )
                return result
            assert result.returncode == 0, result.stdout + result.stderr
            if expected is not None:
                program = workspaces[index] / (
                    ".bin/bin/app.exe" if os.name == "nt" else ".bin/bin/app"
                )
                observed = subprocess.run(
                    [str(program)], cwd=workspaces[index], capture_output=True
                ).returncode
                assert observed == expected, (observed, expected)
            assert (workspaces[index] / "MODULE.bazel").read_text() == bootstrap
            return result

        try:
            marker_times = {
                name: Path(private["components"][name]["path"])
                .joinpath("installation.json")
                .stat()
                .st_mtime_ns
                for name in ("llvm", system)
            }
            for index in range(2):
                workspace = root / ("consumer" + str(index))
                workspace.mkdir()
                workspaces.append(workspace)
                commands.append(
                    [
                        "bazel",
                        "--output_base=" + str(root / ("bazel" + str(index))),
                        "--noworkspace_rc",
                    ]
                )
                (workspace / "MODULE.bazel").write_text(bootstrap)
                (workspace / "TETRO.project").write_text(
                    json.dumps(dict(name="probe", version="1.0", dependencies={}))
                )
                (workspace / "BUILD").write_text(
                    'load("@tetro_toolchain//:defs.bzl", "binary", "setup")\nbinary(name = "app")\nsetup()\n'
                )
                files = workspace / "source/probe/app"
                files.mkdir(parents=True)
                (files / "local.hpp").write_text("#define LOCAL_VALUE 2\n")
                (files / "main.cpp").write_text(
                    '#include <stdio.h>\n#include <immintrin.h>\n#include <tetro_sdk_probe.h>\n#include "local.hpp"\nint main() { int values[8]; _mm256_storeu_si256((__m256i*)values, _mm256_set1_epi32(SDK_VALUE)); printf("%d\\n", values[0]); return 1 + LOCAL_VALUE + values[0]; }\n'
                )
                execute(index, ["run", ":setup"])
                execute(index, ["build", ":app"], 19)
            assert marker_times == {
                name: Path(private["components"][name]["path"])
                .joinpath("installation.json")
                .stat()
                .st_mtime_ns
                for name in ("llvm", system)
            }
            assert (root / "bazel0").resolve().is_relative_to(root)
            subprocess.run(
                commands[0] + ["clean", "--expunge"], cwd=workspaces[0], check=True
            )
            execute(0, ["run", ":setup"])
            execute(0, ["build", ":app"], 19)
            assert marker_times == {
                name: Path(private["components"][name]["path"])
                .joinpath("installation.json")
                .stat()
                .st_mtime_ns
                for name in ("llvm", system)
            }
            local = workspaces[0] / "source/probe/app/local.hpp"
            local.write_text("#define LOCAL_VALUE 3\n")
            execute(0, ["build", ":app"], 20)
            main = workspaces[0] / "source/probe/app/main.cpp"
            main.write_text(main.read_text().replace("return 1 +", "return 2 +"))
            execute(0, ["build", ":app"], 21)
            sdk_header.write_text("#define SDK_VALUE 32\n")
            execute(0, ["build", ":app"], 21)
            catalog_path = sdk_source / "tools.json"
            catalog = json.loads(catalog_path.read_text())
            catalog[system]["revision"] += 1
            catalog_path.write_text(json.dumps(catalog))
            with patch.dict(os.environ, {"TETRO_TOOLCHAIN_ROOT": str(tools)}):
                upgraded = installation.describe(sdk_source)
            upgraded_sdk = clone_installation(upgraded["components"][system], sdk)
            if os.name == "nt":
                normalize.windows(upgraded_sdk, upgraded_sdk.as_posix())
            execute(0, ["build", ":app"], 37)
            query = json.loads(
                execute(
                    0, ["aquery", 'mnemonic("CppCompile", :app)', "--output=jsonproto"]
                ).stdout
            )
            names = {record["label"] for record in query["pathFragments"]}
            assert "local.hpp" in names and "installation.identity" in names, names
            assert not names.intersection(
                {"stdio.h", "immintrin.h", "tetro_sdk_probe.h"}
            ), names
            development = Path(private["components"]["llvm"]["path"])
            development_header = (
                development
                / "lib/clang"
                / private["components"]["llvm"]["resource"]
                / "include/tetro_development_probe.h"
            )
            development_header.write_text("#define DEVELOPMENT_VALUE 8\n")
            main.write_text(
                "#include <tetro_development_probe.h>\n"
                + main.read_text().replace(
                    "return 2 +", "return 2 + DEVELOPMENT_VALUE +"
                )
            )
            options.append("--repo_env=BAZEL_LLVM=" + str(development))
            execute(0, ["run", ":setup"])
            editor = json.loads(
                (workspaces[0] / ".vscode/c_cpp_properties.json").read_text()
            )["configurations"][0]
            assert Path(editor["compilerPath"]).parent.parent == development
            execute(0, ["build", ":app"], 45)
            development_header.write_text("#define DEVELOPMENT_VALUE 16\n")
            execute(0, ["build", ":app"], 53)
            if os.name == "nt":
                windows = root / "windows-development"
                for current, destination in {
                    "include/crt": "VC/Tools/MSVC/1/include",
                    "lib/crt": "VC/Tools/MSVC/1/lib/x64",
                    **{
                        "include/" + name: "Windows Kits/10/Include/1/" + name
                        for name in ("ucrt", "shared", "um", "winrt")
                    },
                    **{
                        "lib/" + name: "Windows Kits/10/Lib/1/" + name + "/x64"
                        for name in ("ucrt", "um")
                    },
                }.items():
                    shutil.copytree(
                        upgraded_sdk / current,
                        windows / destination,
                        copy_function=os.link,
                    )
                options.append("--repo_env=TETRO_WINDOWS_SDK=" + str(windows))
                execute(0, ["run", ":setup"])
                editor = json.loads(
                    (workspaces[0] / ".vscode/c_cpp_properties.json").read_text()
                )["configurations"][0]
                assert (windows / "VC/Tools/MSVC/1/include").as_posix() in editor[
                    "includePath"
                ]
                execute(0, ["build", ":app"], 53)
                (
                    windows / "Windows Kits/10/Include/1/ucrt/tetro_sdk_probe.h"
                ).write_text("#define SDK_VALUE 64\n")
                execute(0, ["build", ":app"], 85)
            empty = root / "empty-installation"
            empty_options = [
                option for option in options if not option.startswith("--repo_env=")
            ] + ["--repo_env=TETRO_TOOLCHAIN_ROOT=" + str(empty)]
            result = subprocess.run(
                commands[0] + ["build", ":app"] + empty_options,
                cwd=workspaces[0],
                capture_output=True,
                text=True,
            )
            assert (
                result.returncode and "bazel run :setup" in result.stderr
            ), result.stderr
            result = subprocess.run(
                commands[0] + ["run", ":setup"] + empty_options + ["--", "--help"],
                cwd=workspaces[0],
                capture_output=True,
                text=True,
            )
            assert result.returncode == 0 and "--target" in result.stdout, (
                result.stdout + result.stderr
            )
            assert not empty.exists()
        finally:
            for command, workspace in zip(commands, workspaces):
                subprocess.run(command + ["shutdown"], cwd=workspace, check=True)
    print(
        "Shared setup reuse, opaque SDK headers, installation upgrades, mutable overrides and cold setup passed."
    )


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve())
