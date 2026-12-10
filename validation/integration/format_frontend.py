# Copyright (c) 2023-present Matt Kaes and contributors

"""Exercise unsaved buffers, packaged tools and shared installation reuse."""

import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import zipfile
from unittest.mock import patch

sys.path.insert(0, str(Path("source/sdk").resolve()))
import acquire
import installation
import formatter


def verify_setup(root):
    main = runpy.run_path(
        str(Path(".bin/bin/setup.py").absolute()), run_name="setup_fixture"
    )["main"]
    workspace = root / "workspace"
    workspace.mkdir()
    environment = dict(BUILD_WORKSPACE_DIRECTORY=str(workspace))
    with patch.dict(os.environ, environment), patch("acquire.install") as install:
        with patch.object(sys, "argv", ["setup"]), patch(
            "shutil.which",
            side_effect=AssertionError("ordinary setup installs an editor"),
        ):
            main()
            settings = workspace / ".vscode/settings.json"
            original = settings.read_bytes(), settings.stat().st_mtime_ns
            main()
            assert (settings.read_bytes(), settings.stat().st_mtime_ns) == original
            assert json.loads(original[0])["[cpp]"]["editor.formatOnSave"] is False
        assert "formatter" in install.call_args.args[1]
        assert "llvm_development" not in install.call_args.args[1]
        with patch.object(sys, "argv", ["setup", "--editor"]), patch(
            "shutil.which", return_value="code"
        ), patch("subprocess.run") as run:
            main()
            assert run.call_args_list[0].args[0] == ["bazel", "build", ":format"]
            assert run.call_args.args[0][:2] == ["code", "--install-extension"]
            assert Path(run.call_args.args[0][2]).suffix == ".vsix"
        original = settings.read_bytes(), settings.stat().st_mtime_ns
        assert json.loads(original[0])["[cpp]"]["editor.formatOnSave"] is True
        with patch.object(sys, "argv", ["setup"]), patch(
            "shutil.which",
            side_effect=AssertionError("ordinary setup reinstalls an editor"),
        ), patch("subprocess.run") as run:
            main()
            run.assert_called_once()
            assert run.call_args.args[0] == ["bazel", "build", ":format"]
            assert (settings.read_bytes(), settings.stat().st_mtime_ns) == original


def verify(executable, archive, node):
    executable = Path(executable).resolve()
    style = Path("source/bazel/rules/.clang-format").resolve()
    with tempfile.TemporaryDirectory(
        prefix="format-frontend-", dir=".bin"
    ) as temporary:
        root = Path(temporary).resolve()
        source = root / "value.cpp"
        original = b"// An unchanged file on disk.\n"
        source.write_bytes(original)
        content = "// A readable café comment.\nauto value()->bool{return true;}\n"
        arguments = [str(executable), "--style", str(style), "--stdin", str(source)]
        environment = dict(os.environ, BUILD_WORKSPACE_DIRECTORY=str(root))
        result = subprocess.run(
            arguments, input=content.encode(), capture_output=True, env=environment
        )
        assert result.returncode in (0, 1), result.stderr
        assert b"caf\xc3\xa9" in result.stdout, result.stdout
        assert b"auto value() -> bool" in result.stdout, result.stdout
        assert not result.stdout.startswith(b"Native format:"), result.stdout
        assert source.read_bytes() == original
        repeated = subprocess.run(
            arguments, input=result.stdout, capture_output=True, env=environment
        )
        assert repeated.stdout == result.stdout, repeated.stderr
        assert repeated.returncode in (0, 1), repeated.stderr
        assert b"\r\n" not in repeated.stdout
        source.unlink()
        unsaved = subprocess.run(
            arguments, input=content.encode(), capture_output=True, env=environment
        )
        assert (
            unsaved.returncode in (0, 1) and unsaved.stdout == result.stdout
        ), unsaved.stderr
        assert not source.exists()
        source.write_bytes(original)
        failed = subprocess.run(
            arguments, input=b"class {", capture_output=True, env=environment
        )
        assert failed.returncode == 2 and not failed.stdout, failed
        assert source.read_bytes() == original
        invalid = subprocess.run(
            arguments + ["--check"], input=b"", capture_output=True, env=environment
        )
        assert invalid.returncode == 2 and not invalid.stdout, invalid

        archive = Path(archive).resolve()
        catalog = installation.specifications(Path("source/sdk"), installation.host())
        record = catalog["formatter"]
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        assert record["archive"]["sha256"] == digest
        wrong = root / "wrong-pin.json"
        wrong.write_text(
            json.dumps(
                dict(
                    formatter=dict(
                        archives={installation.host(): dict(sha256="0" * 64)}
                    )
                )
            ),
            encoding="utf-8",
        )
        try:
            formatter.verify(archive, wrong, installation.host(), root / "rejected.zip")
        except ValueError:
            pass
        else:
            raise AssertionError(
                "Release accepted an archive with the wrong installation pin"
            )
        assert not (root / "rejected.zip").exists()
        with zipfile.ZipFile(archive) as payload:
            with zipfile.ZipFile(
                io.BytesIO(payload.read("editor/toolchain-formatter.vsix"))
            ) as vsix:
                metadata = json.loads(vsix.read("extension/package.json"))
                assert (
                    metadata["publisher"] + "." + metadata["name"]
                    == "tetrodotoxin.toolchain-formatter"
                )
                assert "extension/client.js" in vsix.namelist()
        local = root / "installed"
        destination = local / "formatter" / record["identity"]
        record = dict(record, path=str(destination))
        description = dict(
            root=str(local),
            system=installation.host(),
            components=dict(formatter=record),
        )
        with patch("acquire.download", return_value=archive):
            acquire.install(description, ["formatter"])
        marker = destination / "installation.identity"
        timestamp = marker.stat().st_mtime_ns
        with patch(
            "acquire.populate", side_effect=AssertionError("formatter installed twice")
        ):
            acquire.install(description, ["formatter"])
        assert marker.stat().st_mtime_ns == timestamp
        installed = destination / (
            "bin/format_native.exe" if os.name == "nt" else "bin/format_native"
        )
        result = subprocess.run([str(installed), "--help"], capture_output=True)
        assert result.returncode == 0 and b"--stdin" in result.stdout, result
        result = subprocess.run(
            [str(installed), "--style", str(style), "--stdin", str(source)],
            input=content.encode(),
            capture_output=True,
            env=environment,
        )
        assert (
            result.returncode in (0, 1) and b"auto value() -> bool" in result.stdout
        ), result.stderr
        verify_setup(root)

    subprocess.run([node, "validation/integration/format_editor.js"], check=True)
    print(
        "Native buffers preserve disk content; packaged tools and editor revision checks passed."
    )


if __name__ == "__main__":
    verify(*sys.argv[1:])
