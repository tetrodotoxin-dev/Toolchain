# Copyright (c) 2023-present Matt Kaes and contributors

"""Share identical LLVM programs inside a versioned installation."""

from collections import defaultdict
import hashlib
import os
from pathlib import Path
import stat
import sys
import tempfile


def normalize(root):
    directory = root / "bin"
    groups = defaultdict(list)
    for path in sorted(directory.iterdir()):
        metadata = path.lstat()
        if not stat.S_ISREG(metadata.st_mode):
            continue
        if getattr(metadata, "st_file_attributes", 0) & 0x400:
            continue
        groups[(metadata.st_size, stat.S_IMODE(metadata.st_mode))].append(path)

    failures = 0
    with tempfile.TemporaryDirectory(prefix=".aliases-", dir=directory) as temporary:
        temporary = Path(temporary)
        for paths in groups.values():
            if len(paths) < 2:
                continue
            programs = {}
            identities = {}
            for path in paths:
                metadata = path.stat()
                identity = (metadata.st_dev, metadata.st_ino)
                if identity in identities:
                    continue
                with path.open("rb") as source:
                    digest = hashlib.file_digest(source, "sha256").digest()
                if digest not in programs:
                    programs[digest] = path
                    identities[identity] = path
                    continue

                # A hard link survives cache relocation. Create it before
                # replacing the copy so unsupported filesystems retain it.
                replacement = temporary / path.name
                try:
                    os.link(programs[digest], replacement)
                    replacement.replace(path)
                except OSError:
                    replacement.unlink(missing_ok=True)
                    failures += 1
                    continue
                identities[identity] = programs[digest]

    if failures:
        print(
            f"LLVM retained {failures} executable copies because hard links were unavailable.",
            file=sys.stderr,
        )


if __name__ == "__main__":
    normalize(Path(sys.argv[1]))
