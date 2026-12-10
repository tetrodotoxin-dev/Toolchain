# Copyright (c) 2023-present Matt Kaes and contributors

"""Check verified acquisition, installation publication and concurrent reuse."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import sys
import shutil
import tempfile
import threading
import time
import urllib.error
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path("source/sdk").resolve()))
import acquire
import installation


def verify():
    with tempfile.TemporaryDirectory(prefix="installation-", dir=".bin") as temporary:
        root = Path(temporary).resolve()
        archive = root / "node.zip"
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("node-v1.0-test/node.exe", b"program")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        cached = acquire.download(root, archive.as_uri(), digest)
        assert cached.read_bytes() == archive.read_bytes()
        with patch(
            "urllib.request.urlopen",
            side_effect=AssertionError("cached archive was downloaded again"),
        ):
            assert acquire.download(root, archive.as_uri(), digest) == cached

        home = root / "home"
        user = os.environ.get("USERNAME") or os.environ.get("USER", "")
        bazel = (
            home / ("_bazel_" + user)
            if os.name == "nt"
            else home / ".cache/bazel" / ("_bazel_" + user)
        )
        vendor = bazel / "cache/repos/v1/content_addressable/sha256" / digest / "file"
        vendor.parent.mkdir(parents=True)
        os.link(archive, vendor)
        os.link(vendor, cached.with_suffix(".partial"))
        cached.unlink()
        with patch("pathlib.Path.home", return_value=home), patch(
            "urllib.request.urlopen",
            side_effect=AssertionError("Bazel's cached archive was downloaded again"),
        ):
            assert acquire.download(root, archive.as_uri(), digest) == cached
        assert cached.read_bytes() == archive.read_bytes()

        try:
            acquire.download(root, archive.as_uri(), "0" * 64)
        except ValueError as error:
            assert "checksum" in str(error)
        else:
            raise AssertionError("Wrong checksum was accepted")
        assert not (root / "downloads" / ("0" * 64)).exists()
        assert not list((root / "downloads").glob("*.partial"))

        record = dict(
            version="1.0",
            identity="test",
            path=str(root / "node/test"),
            archive=dict(platform="test", extension="zip", sha256=digest),
        )
        description = dict(
            root=str(root), system="windows", components=dict(node=record)
        )
        with patch("acquire.download", return_value=archive):
            acquire.install(description, ["node"])
        destination = Path(record["path"])
        marker = destination / "installation.json"
        assert (destination / "node.exe").read_bytes() == b"program"
        assert json.loads(marker.read_text())["identity"] == "test"
        modified = marker.stat().st_mtime_ns
        with patch(
            "acquire.populate",
            side_effect=AssertionError("completed installation was populated again"),
        ):
            acquire.install(description, ["node"])
        assert marker.stat().st_mtime_ns == modified

        record = dict(record, identity="failed", path=str(root / "node/failed"))
        description["components"]["node"] = record
        with patch(
            "acquire.populate", side_effect=ValueError("interrupted installation")
        ):
            try:
                acquire.install(description, ["node"])
            except ValueError:
                pass
            else:
                raise AssertionError("Failed installation was published")
        assert not Path(record["path"]).exists()
        assert not Path(record["path"] + ".installing").exists()

        with patch("acquire.populate"):
            try:
                acquire.install(description, ["node"])
            except ValueError as error:
                assert "missing node.exe" in str(error)
            else:
                raise AssertionError("Incomplete installation was published")
        assert not Path(record["path"]).exists()

        record = dict(record, identity="concurrent", path=str(root / "node/concurrent"))
        description["components"]["node"] = record
        count = 0
        lock = threading.Lock()

        def populate(name, value, shared, staging, system):
            nonlocal count
            with lock:
                count += 1
            time.sleep(0.05)
            (staging / "node.exe").write_bytes(b"program")

        with patch("acquire.populate", side_effect=populate):
            with ThreadPoolExecutor(max_workers=2) as workers:
                list(
                    workers.map(
                        lambda _: acquire.install(description, ["node"]), range(2)
                    )
                )
        assert count == 1

        bad = root / "bad.zip"
        with zipfile.ZipFile(bad, "w") as output:
            output.writestr("../escaped", b"bad")
        try:
            acquire.extract(bad, root / "extract")
        except ValueError:
            pass
        else:
            raise AssertionError("Archive escaped the extraction directory")
        assert not (root / "escaped").exists()
    print(
        "Archive verification, completed-install reuse, failed publication and concurrent setup passed."
    )


def identities():
    with tempfile.TemporaryDirectory(
        prefix="installation-identities-", dir=".bin"
    ) as temporary:
        directory = Path(temporary)
        for name in ("tools.json", "windows.json", "linux.json"):
            shutil.copyfile(Path("source/sdk") / name, directory / name)
        baseline = installation.specifications(directory, "windows")
        catalog = json.loads((directory / "tools.json").read_text())
        catalog["linux"]["revision"] += 1
        (directory / "tools.json").write_text(json.dumps(catalog))
        unrelated = installation.specifications(directory, "windows")
        assert unrelated["pcre2"]["identity"] == baseline["pcre2"]["identity"]
        catalog["llvm"]["revision"] += 1
        (directory / "tools.json").write_text(json.dumps(catalog))
        changed = installation.specifications(directory, "windows")
        assert changed["pcre2"]["identity"] != baseline["pcre2"]["identity"]
        assert changed["windows"]["identity"] == baseline["windows"]["identity"]
        assert (
            changed["llvm_development"]["identity"]
            == baseline["llvm_development"]["identity"]
        )
        catalog["windows"]["revision"] += 1
        (directory / "tools.json").write_text(json.dumps(catalog))
        host_changed = installation.specifications(directory, "windows")
        assert host_changed["pcre2"]["identity"] != changed["pcre2"]["identity"]
        assert host_changed["llvm"]["identity"] == changed["llvm"]["identity"]
    print(
        "Matcher identity follows its compiler and host SDK without invalidating unrelated installations."
    )


def mirrors():
    package = dict(path="pool/example.deb", sha256="a" * 64)
    missing = urllib.error.HTTPError("mirror", 404, "not available", {}, None)
    with patch(
        "acquire.download", side_effect=[missing, Path("verified.deb")]
    ) as download:
        result = acquire.ubuntu_package(Path("cache"), "pinned", package)
    assert result == Path("verified.deb")
    assert (
        download.call_args_list[0].args[1]
        == "https://archive.ubuntu.com/ubuntu/pool/example.deb"
    )
    assert (
        download.call_args_list[1].args[1]
        == "https://snapshot.ubuntu.com/ubuntu/pinned/pool/example.deb"
    )
    assert all(call.args[2] == package["sha256"] for call in download.call_args_list)
    with patch(
        "acquire.download", side_effect=ValueError("checksum mismatch")
    ) as download:
        try:
            acquire.ubuntu_package(Path("cache"), "pinned", package)
        except ValueError:
            pass
        else:
            raise AssertionError("A mismatched archive was accepted")
    assert download.call_count == 1


if __name__ == "__main__":
    verify()
    identities()
    mirrors()
