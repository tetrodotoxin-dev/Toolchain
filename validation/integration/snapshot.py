# Copyright (c) 2023-present Matt Kaes and contributors

"""Verify that snapshots preserve one clean Git commit exactly."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import tarfile
import tempfile


def run(snapshot, root, version, status=0):
    output = io.StringIO()
    with redirect_stdout(output), redirect_stderr(output):
        result = snapshot(
            root,
            "toolchain",
            version,
            Path("source/bazel/bootstrap.MODULE.bazel").resolve(),
        )

    assert result == status, output.getvalue()
    return output.getvalue()


if __name__ == "__main__":
    version = "1.0.0"
    with tempfile.TemporaryDirectory(
        prefix="toolchain-snapshot-test-\u00e9-"
    ) as temporary:
        directory = Path(temporary)
        driver = directory / "sdk.py"
        driver.write_bytes(Path("source/bazel/release/sdk.py").read_bytes())
        snapshot = runpy.run_path(str(driver))["snapshot"]
        root = directory / "repository"
        root.mkdir()
        subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)
        subprocess.run(
            ["git", "config", "user.email", "validation@tetrodotoxin.dev"],
            cwd=root,
            check=True,
        )

        subprocess.run(
            ["git", "config", "user.name", "Toolchain Validation"],
            cwd=root,
            check=True,
        )

        (root / ".gitignore").write_text(".bin/\nignored.txt\n")
        (root / "source").mkdir()
        (root / "TETRO.project").write_text(
            json.dumps({"name": "toolchain", "version": version, "dependencies": {}}),
            encoding="utf-8",
        )

        executable = root / "source/tool.sh"
        executable.write_text("#!/bin/sh\nexit 0\n")
        executable.chmod(0o755)
        (root / "README.md").write_text("snapshot fixture\n")
        (root / "ignored.txt").write_text("ignored\n")
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(
            ["git", "update-index", "--chmod=+x", "source/tool.sh"],
            cwd=root,
            check=True,
        )

        environment = os.environ.copy()
        environment.update(
            {
                "GIT_AUTHOR_DATE": "2000-01-01T00:00:00+00:00",
                "GIT_COMMITTER_DATE": "2000-01-01T00:00:00+00:00",
            }
        )

        subprocess.run(
            ["git", "commit", "--quiet", "-m", "snapshot fixture"],
            cwd=root,
            env=environment,
            check=True,
        )

        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

        first = run(snapshot, root, version)
        archive = root / f".bin/release/toolchain-{version}-source.tar.gz"
        assert archive.exists(), first
        generated = root / ".bin/release"
        assert (generated / "TETRO.project").read_bytes() == (
            root / "TETRO.project"
        ).read_bytes()
        bootstrap = (generated / "MODULE.bazel").read_text(encoding="utf-8")
        assert hashlib.sha256(archive.read_bytes()).hexdigest() in bootstrap
        assert "@TOOLCHAIN_" not in bootstrap
        assert 'use_repo(packages, "packages")' in bootstrap
        assert f"/toolchain-{version}-source.tar.gz" in bootstrap

        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        assert archive.with_name(archive.name + ".sha256").read_bytes() == (
            digest + "  " + archive.name + "\n"
        ).encode("utf-8")

        assert archive.with_name(archive.name + ".commit").read_bytes() == (
            commit + "\n"
        ).encode("utf-8")

        with tarfile.open(archive, "r:gz") as contents:
            names = contents.getnames()
            assert names == [
                ".gitignore",
                "README.md",
                "TETRO.project",
                "source",
                "source/tool.sh",
            ], names

            assert contents.getmember("source/tool.sh").mode & 0o111

        run(snapshot, root, version)
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == digest
        (root / "README.md").write_text("dirty fixture\n")

        failure = run(snapshot, root, version, status=1)
        assert "snapshot requires a clean Git worktree" in failure

    print("Git snapshot checks passed.")
