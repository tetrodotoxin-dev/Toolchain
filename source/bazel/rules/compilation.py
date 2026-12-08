# Copyright (c) 2023-present Matt Kaes and contributors

"""Attach the execution directory to configured Bazel compiler commands."""

import json
from pathlib import Path
import sys


def main():
    source, destination = map(Path, sys.argv[1:])
    commands = json.loads(source.read_text(encoding="utf-8"))
    directory = str(Path.cwd())
    for command in commands:
        command["directory"] = directory
    destination.write_text(json.dumps(commands, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
