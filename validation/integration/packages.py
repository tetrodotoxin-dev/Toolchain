# Copyright (c) 2023-present Matt Kaes and contributors

"""Resolve descriptor graphs through real Bazel extensions and archive downloads.

Small SDK-shaped archives exercise repository acquisition and target discovery.
Their placeholder libraries are query inputs; native SDK consumers establish
compilation and linking independently.
"""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import zipfile


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dependencies(**versions):
    return {"github.com": {"example": versions}} if versions else {}


def descriptor(name, version="1.0", **versions):
    return dict(name=name, version=version, dependencies=dependencies(**versions))


def release(mirror, name, version="1.0", **versions):
    directory = mirror / "github.com/example" / name / version
    directory.mkdir(parents=True)
    project = descriptor(name, version, **versions)
    (directory / "TETRO.project").write_text(json.dumps(project), encoding="utf-8")
    headers = directory / f"{name}-{version}-headers.zip"
    with zipfile.ZipFile(headers, "w") as archive:
        for path in [
            "toolchain/export.h",
            "toolchain/compile/allocation.hpp",
            "toolchain/compile/source_location.hpp",
            "toolchain/memory/lifetime.hpp",
            "toolchain/toolchain.h",
            "toolchain/toolchain.hpp",
            name + "/api.h",
        ]:
            archive.writestr("include/" + path, "\n")

    platform = "windows-x86_64-msvc" if os.name == "nt" else "linux-x86_64-v3"
    records = [f"{digest(headers)}  {headers.name}\n"]
    for linkage in ["static", "shared"]:
        binary = "lib/" + name + ("_static.lib" if linkage == "static" else ".dll")
        interface = "lib/" + name + ".lib" if linkage == "shared" else None
        contents = {binary: b"query-only library\n"}
        if interface:
            contents[interface] = b"query-only interface\n"

        references = [
            {
                "package": "github.com/example/" + dependency,
                "component": "api",
                "linkage": linkage,
            }
            for dependency in versions
        ]
        metadata = dict(
            project=name.upper(),
            linkage=linkage,
            library=binary,
            interface=interface,
            defines=[name.upper() + "_STATIC=1"] if linkage == "static" else [],
            linkopts=[],
            runtime=[],
            archives=[],
            system=[],
            components={
                "api": dict(
                    headers=[name + "/api.h"],
                    defines=[],
                    dependencies=[],
                    external_dependencies=references,
                )
            },
            external_dependencies=references,
            sha256={path: hashlib.sha256(content).hexdigest() for path, content in contents.items()},
        )
        path = directory / f"{name}-{version}-{platform}-{linkage}.zip"
        with zipfile.ZipFile(path, "w") as archive:
            for member, content in contents.items():
                archive.writestr(member, content)
            archive.writestr("sdk.json", json.dumps(metadata))
        records.append(f"{digest(path)}  {path.name}\n")

    checksums = directory / f"{name}-{version}-sha256.txt"
    checksums.write_text("".join(records), encoding="utf-8", newline="\n")
    return directory


def verify(toolchain):
    version = toolchain.name.removeprefix("toolchain-").removesuffix("-source.tar.gz")
    with tarfile.open(toolchain, "r:gz") as archive:
        bootstrap = archive.extractfile("source/bazel/bootstrap.MODULE.bazel").read().decode()
    bootstrap = bootstrap.replace("@TOOLCHAIN_VERSION@", version).replace("@TOOLCHAIN_SHA256@", digest(toolchain))
    remote = f"https://github.com/tetrodotoxin-dev/Toolchain/releases/download/v{version}/toolchain-{version}-source.tar.gz"
    bootstrap = bootstrap.replace(remote, toolchain.as_uri())

    with tempfile.TemporaryDirectory(prefix="toolchain-packages-") as temporary:
        root = Path(temporary)
        workspace = root / "consumer"
        workspace.mkdir()
        mirror = root / "releases"
        release(mirror, "leaf")
        release(mirror, "leaf", "2.0")
        release(mirror, "parent", leaf="1.0")
        release(mirror, "cycle_a", cycle_b="1.0")
        release(mirror, "cycle_b", cycle_a="1.0")
        broken = release(mirror, "broken")
        checksums = broken / "broken-1.0-sha256.txt"
        text = checksums.read_text(encoding="utf-8").splitlines()
        text[0] = "0" * 64 + "  broken-1.0-headers.zip"
        checksums.write_text("\n".join(text) + "\n", encoding="utf-8")

        module = workspace / "MODULE.bazel"
        module.write_text(bootstrap, encoding="utf-8", newline="\n")
        (workspace / "BUILD").write_text("", encoding="utf-8")
        project = workspace / "TETRO.project"
        command = ["bazel", "--output_base=" + str(root / "bazel"), "--noworkspace_rc"]

        def query(value, target, error=None):
            project.write_text(json.dumps(value), encoding="utf-8")
            result = subprocess.run(
                command + ["query", target, "--repo_env=TETRO_PACKAGE_MIRROR=" + mirror.as_uri()],
                cwd=workspace,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            if error:
                assert result.returncode != 0, result.stdout
                assert error.lower() in result.stderr.lower(), result.stderr
            else:
                assert result.returncode == 0, result.stdout + result.stderr
            assert module.read_text(encoding="utf-8") == bootstrap
            return result.stdout

        try:
            mixed_case = dict(name="consumer", version="1.0", dependencies={"github.com": {"EXAMPLE": {"Parent": "1.0"}}})
            assert "@packages//parent:api" in query(mixed_case, "@packages//parent:api")
            value = descriptor("consumer", parent="1.0")
            assert "@packages//parent:api" in query(value, "@packages//parent:api")
            assert "@packages//leaf/static:api" in query(value, "@packages//leaf/static:api")
            graph = query(value, "deps(@packages//parent:api)")
            assert "leaf/api.h" in graph, graph
            lock = (workspace / "MODULE.bazel.lock").read_text(encoding="utf-8")
            metadata = mirror / "github.com/example/parent/1.0/TETRO.project"
            assert metadata.as_uri() in lock and digest(metadata) in lock, lock

            duplicate = dict(name="consumer", version="1.0", dependencies={"github.com": {"example": {"parent": "1.0"}, "EXAMPLE": {"Parent": "2.0"}}})
            query(duplicate, "@packages//parent:api", "Conflicting package versions")
            query(descriptor("consumer", parent="1.0", leaf="2.0"), "@packages//parent:api", "Conflicting package versions")
            query(descriptor("consumer", cycle_a="1.0"), "@packages//cycle_a:api", "contains a cycle")
            query(descriptor("consumer", broken="1.0"), "@packages//broken:api", "checksum")
            query(descriptor("consumer", parent=1.0), "@packages//parent:api", "exact version strings")
            query(dict(name="consumer", version="1.0", dependencies={"unsupported.example": {}}), "@packages//parent:api", "Unsupported package host")
            project.unlink()
            result = subprocess.run(command + ["query", "@packages//parent:api"], cwd=workspace, capture_output=True, text=True)
            assert result.returncode != 0 and "TETRO.project" in result.stderr, result.stderr
        finally:
            subprocess.run(command + ["shutdown"], cwd=workspace, check=True)

    print("Portable package graphs, lockfile hashes, fixed bootstrap and rejection cases passed.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve())
