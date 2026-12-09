# Copyright (c) 2023-present Matt Kaes and contributors

"""Install shared tools and unchanged editor configuration from bazel run."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def main():
    configuration = Path(__file__).absolute().with_suffix(".files")
    sys.path.insert(0, str(configuration))
    import acquire

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--all",
        action="store_true",
        help="install Linux, Windows and Web target environments",
    )
    parser.add_argument(
        "--development",
        action="store_true",
        help="install LLVM development headers and libraries for Toolchain source tools",
    )
    parser.add_argument(
        "--target", choices=("linux", "windows", "web"), action="append", default=[]
    )
    parser.add_argument(
        "--editor",
        action="store_true",
        help="install the bundled VS Code formatter and enable format on save",
    )
    arguments = parser.parse_args()
    description = json.loads(
        (configuration / "installation.json").read_text(encoding="utf-8")
    )
    targets = set(
        ("linux", "windows", "web")
        if arguments.all
        else [description["system"], *arguments.target]
    )
    names = ["llvm"] + sorted(targets)
    if "formatter" in description["components"]:
        names.append("formatter")
    if arguments.development:
        names.extend(["llvm_development", "pcre2"])
    if "web" in targets:
        names.append("node")
    overrides = description["overrides"]
    names = [name for name in names if not overrides.get(name)]
    acquire.install(description, names)

    workspace = Path(os.environ["BUILD_WORKSPACE_DIRECTORY"])
    editor = arguments.editor
    settings = workspace / ".vscode/settings.json"
    if settings.is_file():
        previous = json.loads(settings.read_text(encoding="utf-8"))
        editor |= (
            previous.get("[cpp]", {}).get("editor.defaultFormatter")
            == "tetrodotoxin.toolchain-formatter"
        )
    formatter = description["components"].get("formatter")
    if editor and not formatter:
        raise ValueError("The native formatter is not packaged for this host yet")
    for source in [configuration / ".bazelrc", *sorted(configuration.glob("*.json"))]:
        if source.name in (
            "tools.json",
            "linux.json",
            "windows.json",
            "installation.json",
        ):
            continue
        destination = (
            workspace / ".bazelrc"
            if source.name == ".bazelrc"
            else workspace / ".vscode" / source.name
        )
        content = source.read_bytes()
        if source.name == "settings.json" and formatter:
            properties = json.loads(content)
            root = Path(formatter["path"])
            suffix = ".exe" if description["system"] == "windows" else ""
            properties["tetrodotoxin.formatter.executable"] = (
                root / ("bin/format_native" + suffix)
            ).as_posix()
            properties["tetrodotoxin.formatter.style"] = (
                root / "share/format.clang-format"
            ).as_posix()
            if editor:
                for language in ("[c]", "[cpp]"):
                    properties[language][
                        "editor.defaultFormatter"
                    ] = "tetrodotoxin.toolchain-formatter"
                    properties[language]["editor.formatOnSave"] = True
            content = (json.dumps(properties, indent=2) + "\n").encode()
        if source.name == "c_cpp_properties.json":
            properties = json.loads(content)
            compiler = Path(
                overrides["llvm"] or description["components"]["llvm"]["path"]
            )
            sdk = Path(description["components"][description["system"]]["path"])
            includes = [
                compiler
                / "lib/clang"
                / description["components"]["llvm"]["resource"]
                / "include"
            ]
            if overrides["llvm"]:
                executable = compiler / (
                    "bin/clang++.exe" if os.name == "nt" else "bin/clang++"
                )
                resource = subprocess.check_output(
                    [str(executable), "-print-resource-dir"], text=True
                ).strip()
                includes = [Path(resource) / "include"]
            if description["system"] == "windows":
                override = overrides["windows"]
                if override:
                    root = Path(override)
                    crt = sorted((root / "VC/Tools/MSVC").iterdir())[-1]
                    headers = sorted((root / "Windows Kits/10/Include").iterdir())[-1]
                    includes += [crt / "include"] + [
                        headers / name for name in ("ucrt", "shared", "um", "winrt")
                    ]
                else:
                    includes += [
                        sdk / "include" / name
                        for name in ("crt", "ucrt", "shared", "um", "winrt")
                    ]
            else:
                includes += [
                    sdk / "usr/include",
                    sdk / "usr/include/x86_64-linux-gnu",
                    sdk / "usr/include/c++/11",
                    sdk / "usr/include/x86_64-linux-gnu/c++/11",
                ]
            for record in properties["configurations"]:
                record["compilerPath"] = (
                    compiler / ("bin/clang++.exe" if os.name == "nt" else "bin/clang++")
                ).as_posix()
                record["includePath"] += [path.as_posix() for path in includes]
            content = (json.dumps(properties, indent=2) + "\n").encode()
        if not destination.is_file() or destination.read_bytes() != content:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
    if editor:
        subprocess.run(["bazel", "build", ":format"], cwd=workspace, check=True)
    if arguments.editor:
        code = shutil.which("code")
        vsix = Path(formatter["path"]) / "editor/toolchain-formatter.vsix"
        if code:
            subprocess.run(
                [code, "--install-extension", str(vsix), "--force"], check=True
            )
        else:
            print(
                'Install the editor extension with: code --install-extension "'
                + str(vsix)
                + '"'
            )
    elif formatter and not editor:
        print(
            "Use `bazel run :setup -- --editor` to install the optional VS Code formatter."
        )
    print("Installed shared tools and Bazel / VS Code configuration.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        print("Toolchain setup: " + str(error), file=sys.stderr)
        raise SystemExit(1)
