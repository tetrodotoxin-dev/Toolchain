# Copyright (c) 2023-present Matt Kaes and contributors

"""Format, test and package a release, then archive its clean Git commit.

Release stages use repository Bazel startup settings. Configure shared output
directories in .bazelrc so nested commands select the same server.
"""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import shutil
import sys


def git(root, *arguments):
    return subprocess.run(
        ["git", *arguments],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout.strip()


def snapshot(root, project, version):
    try:
        repository = Path(git(root, "rev-parse", "--show-toplevel")).resolve()
    except subprocess.CalledProcessError as error:
        print(error.stderr.strip(), file=sys.stderr)
        return 1

    if repository != root:
        print("SDK releases must run from the repository root", file=sys.stderr)
        return 1

    status = git(root, "status", "--porcelain=v1", "--untracked-files=all")
    if status:
        print("snapshot requires a clean Git worktree:", file=sys.stderr)
        print(status, file=sys.stderr)
        return 1

    commit = git(root, "rev-parse", "HEAD")
    directory = root / ".bin/release"
    directory.mkdir(parents=True, exist_ok=True)

    archive = directory / (project + "-" + version + "-source.tar.gz")
    temporary = archive.with_name(archive.name + ".tmp")
    try:
        subprocess.run(
            ["git", "archive", "--format=tar.gz", "--output=" + str(temporary), commit],
            cwd=root,
            check=True,
        )

        temporary.replace(archive)
    finally:
        temporary.unlink(missing_ok=True)

    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_name(archive.name + ".sha256").write_text(
        digest + "  " + archive.name + "\n", encoding="utf-8", newline="\n"
    )

    archive.with_name(archive.name + ".commit").write_text(
        commit + "\n", encoding="utf-8", newline="\n"
    )

    shutil.copyfile(root / "TETRO.project", directory / "TETRO.project")
    if project == "toolchain":
        template = Path(__file__).resolve().parents[1] / "bootstrap.MODULE.bazel"
        content = template.read_text(encoding="utf-8")
        content = content.replace("@TOOLCHAIN_VERSION@", version)
        content = content.replace("@TOOLCHAIN_SHA256@", digest)
        (directory / "MODULE.bazel").write_text(content, encoding="utf-8", newline="\n")

    print("Snapshot: " + str(archive))
    print("Commit: " + commit)
    print("SHA-256: " + digest)
    return 0


def main():
    workspace = os.environ.get("BUILD_WORKSPACE_DIRECTORY")
    execroot = os.environ.get("BUILD_EXECROOT")
    if not workspace or not execroot or len(sys.argv) < 4:
        print("SDK releases run through `bazel run :sdk`", file=sys.stderr)
        return 1

    descriptor = json.loads(
        (Path(workspace) / "TETRO.project").read_text(encoding="utf-8")
    )
    if (descriptor["name"], descriptor["version"]) != (sys.argv[1], sys.argv[2]):
        print("Release identity disagrees with TETRO.project", file=sys.stderr)
        return 1

    command = [os.environ.get("BAZEL_REAL") or "bazel"]
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("RUNFILES_")
    }

    result = subprocess.run(
        [str(Path(execroot) / sys.argv[3])], cwd=workspace, env=environment
    )

    if result.returncode:
        return result.returncode

    options = [
        "-c",
        "opt",
        "--strip=always",
        "--platforms=@bazel_tools//tools:host_platform",
    ]

    stages = [
        ["run", "//:setup", "--", "--all"],
        ["run", "//:tests"],
    ]

    if len(sys.argv) > 4:
        stages.append(["build", *sys.argv[4:]])

    for arguments in stages:
        result = subprocess.run(
            (
                [*command, *arguments]
                if arguments[1] == "//:setup"
                else [*command, *arguments, *options]
            ),
            cwd=workspace,
            env=environment,
        )

        if result.returncode:
            return result.returncode

    if len(sys.argv) > 4:
        output = subprocess.check_output(
            [*command, "info", "bazel-bin", *options],
            cwd=workspace,
            env=environment,
            text=True,
            encoding="utf-8",
        ).strip()

        for package in dict.fromkeys(
            target.split(":", 1)[0].removeprefix("//") for target in sys.argv[4:]
        ):
            print("SDK bundles: " + str(Path(output) / package), flush=True)

    status = snapshot(Path(workspace).resolve(), sys.argv[1], sys.argv[2])
    if status or len(sys.argv) == 4:
        return status

    expression = "set(" + " ".join(sys.argv[4:]) + ")"
    files = subprocess.check_output(
        [*command, "cquery", expression, "--output=files", *options],
        cwd=workspace,
        env=environment,
        text=True,
        encoding="utf-8",
    )
    release = Path(workspace) / ".bin/release"
    for filename in files.splitlines():
        source = Path(execroot) / filename
        shutil.copyfile(source, release / source.name)

    return 0


if __name__ == "__main__":
    sys.exit(main())
