# Copyright (c) 2023-present Matt Kaes and contributors

"""Install verified vendor archives once, publishing readiness after completion."""

from contextlib import contextmanager
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile

import installation
import llvm
import llvm_development
import normalize
import pcre2


@contextmanager
def locked(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt

            if os.fstat(stream.fileno()).st_size == 0:
                stream.write(b"\0")
                stream.flush()
            stream.seek(0)
            import time

            while True:
                try:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as error:
                    if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                        raise
                    time.sleep(0.1)
        else:
            import fcntl

            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def verified(path, checksum):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == checksum


def download(root, url, checksum):
    destination = root / "downloads" / checksum
    with locked(destination.with_suffix(".lock")):
        if destination.is_file() and verified(destination, checksum):
            return destination
        partial = destination.with_suffix(".partial")
        try:
            partial.unlink(missing_ok=True)
            user = os.environ.get("USERNAME") or os.environ.get("USER", "")
            bazel = (
                Path.home() / ("_bazel_" + user)
                if os.name == "nt"
                else Path.home() / ".cache/bazel" / ("_bazel_" + user)
            )
            cached = (
                bazel / "cache/repos/v1/content_addressable/sha256" / checksum / "file"
            )
            if cached.is_file() and verified(cached, checksum):
                try:
                    os.link(cached, partial)
                except OSError:
                    shutil.copyfile(cached, partial)
            else:
                print("Downloading " + url, flush=True)
                request = urllib.request.Request(
                    url, headers={"User-Agent": "Tetrodotoxin-Toolchain/0.8"}
                )
                with urllib.request.urlopen(
                    request, timeout=120
                ) as source, partial.open("wb") as output:
                    shutil.copyfileobj(source, output)
            if not verified(partial, checksum):
                raise ValueError("Archive checksum mismatch: " + url)
            partial.replace(destination)
        finally:
            partial.unlink(missing_ok=True)
    return destination


def extract(archive, root, prefix="", pending=None):
    """Keep vendor links inside the installed target filesystem.

    Deferred links can refer to files supplied by later archive members. File
    links use hard links on Windows, where creating symbolic links may require
    privileges. Directory aliases copy the entries with hard-linked files,
    preserving them when the completed installation moves out of staging.
    """
    root.mkdir(parents=True, exist_ok=True)
    links = [] if pending is None else pending

    def selected(name):
        name = name.removeprefix("./")
        if prefix:
            if not name.startswith(prefix.rstrip("/") + "/"):
                return None
            name = name[len(prefix.rstrip("/")) + 1 :]
        destination = root / name
        if not destination.resolve().is_relative_to(root.resolve()):
            raise ValueError("Archive path leaves installation: " + name)
        return destination

    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as source:
            for member in source.infolist():
                destination = selected(member.filename)
                if destination is None:
                    continue
                if member.is_dir():
                    destination.mkdir(parents=True, exist_ok=True)
                else:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with source.open(member) as data, destination.open("wb") as output:
                        shutil.copyfileobj(data, output)
                    mode = (member.external_attr >> 16) & 0o777
                    if os.name != "nt" and member.create_system == 3 and mode:
                        destination.chmod(mode)
    else:
        with tarfile.open(archive, "r:*") as source:
            for member in source:
                destination = selected(member.name)
                if destination is None:
                    continue
                if member.isdir():
                    destination.mkdir(parents=True, exist_ok=True)
                elif member.isfile():
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with source.extractfile(member) as data, destination.open(
                        "wb"
                    ) as output:
                        shutil.copyfileobj(data, output)
                    destination.chmod(member.mode & 0o777)
                elif member.issym() or member.islnk():
                    target = (
                        (root / member.linkname.lstrip("/"))
                        if member.islnk() or member.linkname.startswith("/")
                        else destination.parent / member.linkname
                    )
                    links.append((destination, target))
        if pending is None:
            finish_links(root, links)


def finish_links(root, links):
    directories = []
    while links:
        remaining = []
        for destination, target in links:
            if not target.resolve().is_relative_to(root.resolve()):
                raise ValueError(
                    "Archive link leaves installation: " + str(destination)
                )
            if not target.exists():
                remaining.append((destination, target))
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists() or destination.is_symlink():
                destination.unlink()
            if os.name == "nt" and target.is_dir():
                directories.append((destination, target))
            elif os.name == "nt":
                os.link(target, destination)
            else:
                destination.symlink_to(
                    os.path.relpath(target, destination.parent),
                    target_is_directory=target.is_dir(),
                )
        if len(remaining) == len(links):
            # Missing optional package targets are omitted by normalization.
            break
        links = remaining
    for destination, target in directories:
        shutil.copytree(target, destination, copy_function=os.link)


def debian(archive, root, links):
    with archive.open("rb") as source:
        if source.read(8) != b"!<arch>\n":
            raise ValueError("Invalid Debian archive")
        while header := source.read(60):
            size = int(header[48:58])
            name = header[:16].decode().strip().rstrip("/")
            if name.startswith("data.tar."):
                payload = root.parent / "payload.tar"
                try:
                    with payload.open("wb") as output:
                        remaining = size
                        while remaining:
                            block = source.read(min(remaining, 1024 * 1024))
                            if not block:
                                raise ValueError("Truncated Debian payload")
                            output.write(block)
                            remaining -= len(block)
                    extract(payload, root, pending=links)
                finally:
                    payload.unlink(missing_ok=True)
                return
            source.seek(size + size % 2, 1)
    raise ValueError("Debian package has no data archive")


def ubuntu_package(root, snapshot, package):
    """Use the archive mirror while available, then the pinned historical copy."""
    for base in (
        "https://archive.ubuntu.com/ubuntu/",
        "https://snapshot.ubuntu.com/ubuntu/" + snapshot + "/",
    ):
        try:
            return download(root, base + package["path"], package["sha256"])
        except urllib.error.URLError:
            if "snapshot.ubuntu.com" in base:
                raise
            print("Ubuntu mirror unavailable, trying the pinned snapshot.", flush=True)


def populate(name, record, root, destination, system):
    pin = record.get("archive", {})
    if name == "formatter":
        url = (
            "https://github.com/tetrodotoxin-dev/Toolchain/releases/download/v"
            + record["version"]
            + "/"
            + pin["asset"]
        )
        extract(download(root, url, pin["sha256"]), destination)
    elif name == "llvm":
        url = (
            "https://github.com/hermeticbuild/hermetic-llvm/releases/download/"
            + record["release"]
            + "/llvm-toolchain-minimal-"
            + record["version"]
            + "-"
            + pin["platform"]
            + ".tar.zst"
        )
        extract(download(root, url, pin["sha256"]), destination)
        suffix = ".exe" if system == "windows" else ""
        library = destination / ("bin/llvm-lib" + suffix)
        if not library.exists():
            os.link(destination / ("bin/llvm-ar" + suffix), library)
        llvm.normalize(destination)
    elif name == "llvm_development":
        asset = pin["asset"]
        url = (
            "https://github.com/llvm/llvm-project/releases/download/"
            + record["release"]
            + "/"
            + asset.replace("+", "%2B")
        )
        llvm_development.extract(
            download(root, url, pin["sha256"]), destination, asset, system
        )
        if system == "linux":
            with tempfile.TemporaryDirectory(
                prefix="compression-", dir=destination
            ) as temporary:
                dependencies = Path(temporary)
                links = []
                for package in pin["packages"].values():
                    archive = ubuntu_package(root, pin["snapshot"], package)
                    debian(archive, dependencies, links)
                finish_links(dependencies, links)
                licenses = destination / "licenses"
                licenses.mkdir()
                for library, package, notice in (
                    ("libz.a", "zlib1g", "Zlib.txt"),
                    ("libzstd.a", "libzstd1", "Zstd.txt"),
                ):
                    shutil.copyfile(
                        dependencies / "usr/lib/x86_64-linux-gnu" / library,
                        destination / "lib" / library,
                    )
                    shutil.copyfile(
                        dependencies / "usr/share/doc" / package / "copyright",
                        licenses / notice,
                    )
    elif name == "pcre2":
        asset = "pcre2-" + record["version"]
        url = (
            "https://github.com/PCRE2Project/pcre2/releases/download/"
            + asset
            + "/"
            + asset
            + ".tar.gz"
        )
        archive = download(root, url, record["sha256"])
        with tempfile.TemporaryDirectory(prefix="build-", dir=destination) as temporary:
            source = Path(temporary)
            extract(archive, source, asset)
            pcre2.build(
                source,
                destination,
                record["compiler"],
                record["sdk"],
                system,
                record["resource"],
            )
    elif name == "windows":
        for package in record["packages"]:
            archive = download(root, package["url"], package["sha256"])
            for prefix, output in package["trees"].items():
                extract(archive, destination / output, prefix)
        normalize.windows(destination, record["path"])
    elif name == "linux":
        links = []
        for package in record["packages"].values():
            archive = ubuntu_package(root, record["snapshot"], package)
            debian(archive, destination, links)
        finish_links(destination, links)
        normalize.linux(destination)
    elif name == "web":
        url = (
            "https://storage.googleapis.com/webassembly/emscripten-releases-builds/"
            + pin["platform"]
            + "/"
            + record["version"]
            + "/wasm-binaries."
            + pin["extension"]
        )
        extract(download(root, url, pin["sha256"]), destination, "install")
        suffix = ".exe" if system == "windows" else ""
        alias = destination / ("bin/clang-cpp" + suffix)
        if not alias.exists():
            os.link(destination / ("bin/clang" + suffix), alias)
        llvm.normalize(destination)
        (destination / "emscripten/.emscripten").write_text(
            'import os\nROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))\nBINARYEN_ROOT = ROOT_DIR\nLLVM_ROOT = os.path.join(ROOT_DIR, "bin")\nNODE_JS = "node"\nFROZEN_CACHE = True\n',
            encoding="utf-8",
        )
        if system == "windows":
            (destination / "em++.bat").write_text(
                '@"%EMSDK_PYTHON%" -B "%~dp0emscripten\\em++.py" %*\n@exit /b %errorlevel%\n',
                encoding="utf-8",
            )
    elif name == "node":
        url = (
            "https://nodejs.org/dist/v"
            + record["version"]
            + "/node-v"
            + record["version"]
            + "-"
            + pin["platform"]
            + "."
            + pin["extension"]
        )
        extract(
            download(root, url, pin["sha256"]),
            destination,
            "node-v" + record["version"] + "-" + pin["platform"],
        )
    else:
        raise ValueError("Unknown installation component: " + name)


def validate(name, record, destination, system):
    suffix = ".exe" if system == "windows" else ""
    if name == "llvm_development":
        for relative in llvm_development.required(system):
            if not (destination / relative).is_file():
                raise ValueError(name + " installation is missing " + str(relative))
        return
    required = {
        "formatter": [
            "bin/format_native" + suffix,
            "share/format.clang-format",
            "editor/toolchain-formatter.vsix",
            "licenses/Toolchain.txt",
            "licenses/LLVM.txt",
            "licenses/PCRE2.txt",
            "licenses/SLJIT.txt",
        ],
        "llvm": [
            "bin/" + program + suffix
            for program in (
                "clang++",
                "clang-cl",
                "clang-format",
                "llvm-lib",
                "llvm-rc",
                "lld-link",
                "wasm-ld",
            )
        ]
        + [
            "lib/clang/" + record.get("resource", "") + "/include/" + header
            for header in ("stddef.h", "immintrin.h")
        ],
        "pcre2": [
            "include/pcre2.h",
            "LICENCE.md",
            "SLJIT-LICENSE",
            "lib/pcre2-8-static.lib" if system == "windows" else "lib/libpcre2-8.a",
        ],
        "windows": [
            "include/ucrt/stdio.h",
            "include/um/fileapi.h",
            "lib/crt/msvcrt.lib",
            "lib/ucrt/ucrt.lib",
            "lib/um/kernel32.lib",
            "case.yaml",
        ],
        "linux": [
            "usr/include/stdio.h",
            "usr/include/c++/11/vector",
            "lib/x86_64-linux-gnu/libc.so.6",
            "usr/lib/gcc/x86_64-linux-gnu/11/libstdc++.so",
        ],
        "web": [
            "emscripten/em++.py",
            "bin/clang++" + suffix,
            "bin/wasm-ld" + suffix,
            "emscripten/cache/sysroot/include/stdio.h",
        ],
        "node": ["node.exe" if system == "windows" else "bin/node"],
    }[name]
    if name == "formatter" and system == "linux":
        required += ["licenses/Zlib.txt", "licenses/Zstd.txt"]
    for relative in required:
        if not (destination / relative).is_file():
            raise ValueError(name + " installation is missing " + relative)


def remove_tree(path, root):
    resolved = path.resolve()
    if resolved == root or not resolved.is_relative_to(root):
        raise ValueError(
            "Installation cleanup leaves the tools directory: " + str(path)
        )
    shutil.rmtree(path)


def install(description, names):
    root = Path(description["root"]).resolve()
    if "pcre2" in names:
        # The library identity includes its pinned compiler and host SDK.
        # Project build overrides do not replace those installation inputs.
        names = list(dict.fromkeys(["llvm", description["system"], *names]))
    for name in names:
        record = description["components"][name]
        destination = Path(record["path"])
        if not destination.resolve().is_relative_to(root):
            raise ValueError(
                "Installation leaves the tools directory: " + str(destination)
            )
        with locked(root / "locks" / (name + ".lock")):
            marker = destination / "installation.json"
            try:
                available = (
                    marker.is_file()
                    and json.loads(marker.read_text(encoding="utf-8")).get("identity")
                    == record["identity"]
                )
            except ValueError:
                available = False
            if available:
                identity = destination / "installation.identity"
                if (
                    not identity.is_file()
                    or identity.read_text().strip() != record["identity"]
                ):
                    identity.write_text(record["identity"] + "\n", encoding="utf-8")
                print("Using " + str(destination), flush=True)
                continue
            staging = destination.with_name(destination.name + ".installing")
            if staging.exists():
                remove_tree(staging, root)
            staging.mkdir(parents=True)
            try:
                print("Installing " + name + " " + record["version"], flush=True)
                populate(name, record, root, staging, description["system"])
                validate(name, record, staging, description["system"])
                published = dict(record)
                if name == "windows":
                    published["runtime"] = [
                        path.relative_to(staging).as_posix()
                        for path in sorted((staging / "runtime").rglob("*.dll"))
                    ]
                (staging / "installation.json").write_text(
                    json.dumps(published, sort_keys=True) + "\n", encoding="utf-8"
                )
                (staging / "installation.identity").write_text(
                    record["identity"] + "\n", encoding="utf-8"
                )
                if destination.exists():
                    remove_tree(destination, root)
                staging.rename(destination)
            finally:
                if staging.exists():
                    remove_tree(staging, root)
            print("Installed " + str(destination), flush=True)
