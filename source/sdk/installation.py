# Copyright (c) 2023-present Matt Kaes and contributors

"""Identify shared installations independently of Bazel repositories.

The recipe revision changes when extraction or normalization changes the
installed layout. Vendor pins and that revision identify an immutable tree;
unrelated Toolchain source edits do not create another installation.
"""

import hashlib
import json
import os
from pathlib import Path
import platform


def host():
    system = platform.system().lower()
    if system not in ("windows", "linux") or platform.machine().lower() not in (
        "amd64",
        "x86_64",
    ):
        raise ValueError("Toolchain supports Linux and Windows x86_64 hosts")
    return system


def home():
    override = os.environ.get("TETRO_TOOLCHAIN_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        return Path(os.environ["LOCALAPPDATA"]) / "Tetrodotoxin/Toolchain"
    return (
        Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
        / "tetrodotoxin/toolchain"
    )


def specifications(directory, system):
    catalog = json.loads((directory / "tools.json").read_text(encoding="utf-8"))
    result = {}
    for name, specification in catalog.items():
        record = {
            key: value for key, value in specification.items() if key != "archives"
        }
        if "archives" in specification:
            if system not in specification["archives"]:
                continue
            record["archive"] = specification["archives"][system]
        if name in ("windows", "linux"):
            record["packages"] = json.loads(
                (directory / (name + ".json")).read_text(encoding="utf-8")
            )
        identity = hashlib.sha256(
            json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        result[name] = dict(record, identity=identity)
    if "pcre2" in result:
        record = result["pcre2"]
        record.pop("identity")
        record["dependencies"] = {
            name: result[name]["identity"] for name in ("llvm", system)
        }
        record["identity"] = hashlib.sha256(
            json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
    return result


def describe(directory):
    system = host()
    root = home()
    components = {}
    for name, specification in specifications(directory, system).items():
        path = (
            root
            / name
            / (specification["version"] + "-" + specification["identity"][:16])
        )
        components[name] = dict(specification, path=path.as_posix())
    if "pcre2" in components:
        components["pcre2"]["compiler"] = components["llvm"]["path"]
        components["pcre2"]["resource"] = components["llvm"]["resource"]
        components["pcre2"]["sdk"] = components[system]["path"]
    return dict(system=system, root=root.as_posix(), components=components)


if __name__ == "__main__":
    print(json.dumps(describe(Path(__file__).resolve().parent)))
