# Copyright (c) 2023-present Matt Kaes and contributors

"""Bundle the native executable, style and redistribution notices deterministically."""

import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import zipfile


def write(archive, name, content):
    info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = (0o100755 if name.startswith("bin/") else 0o100644) << 16
    archive.writestr(info, content, compresslevel=6)


def extension(files, license):
    """Build a local VSIX without npm packages or a marketplace publication."""
    metadata = json.loads(
        next(
            Path(file) for file in files if Path(file).name == "package.json"
        ).read_text(encoding="utf-8")
    )
    manifest = """<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
  <Metadata><Identity Language="en-US" Id="toolchain-formatter" Version="{version}" Publisher="tetrodotoxin"/>
    <DisplayName>Tetrodotoxin Formatter</DisplayName><Description xml:space="preserve">Native C and C++ formatting.</Description>
    <License>extension/LICENSE.txt</License><Properties><Property Id="Microsoft.VisualStudio.Code.Engine" Value="^1.85.0"/></Properties>
  </Metadata><Installation><InstallationTarget Id="Microsoft.VisualStudio.Code" Version="[1.85.0,)"/></Installation>
  <Dependencies/><Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/></Assets>
</PackageManifest>""".format(version=metadata["version"]).encode()
    types = b"""<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="json" ContentType="application/json"/><Default Extension="js" ContentType="application/javascript"/>
  <Default Extension="txt" ContentType="text/plain"/><Default Extension="vsixmanifest" ContentType="text/xml"/>
</Types>"""
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        write(archive, "[Content_Types].xml", types)
        write(archive, "extension.vsixmanifest", manifest)
        write(archive, "extension/LICENSE.txt", Path(license).read_bytes())
        for file in sorted(files):
            write(archive, "extension/" + Path(file).name, Path(file).read_bytes())
    return output.getvalue()


def package(
    output, checksums, binary, style, license, llvm_license, pcre2, development, *editor
):
    files = {
        "bin/" + Path(binary).name: Path(binary),
        "share/format.clang-format": Path(style),
        "licenses/Toolchain.txt": Path(license),
        "licenses/LLVM.txt": Path(llvm_license),
        "licenses/PCRE2.txt": Path(pcre2) / "LICENCE.md",
        "licenses/SLJIT.txt": Path(pcre2) / "SLJIT-LICENSE",
    }
    if Path(binary).suffix != ".exe":
        for name in ("Zlib.txt", "Zstd.txt"):
            files["licenses/" + name] = Path(development) / "licenses" / name
    with zipfile.ZipFile(output, "w") as archive:
        for name, source in sorted(files.items()):
            write(archive, name, source.read_bytes())
        write(archive, "editor/toolchain-formatter.vsix", extension(editor, license))
    digest = hashlib.sha256(Path(output).read_bytes()).hexdigest()
    Path(checksums).write_text(
        digest + "  " + Path(output).name + "\n", encoding="utf-8"
    )


def verify(archive, catalog, system, output):
    record = json.loads(Path(catalog).read_text(encoding="utf-8"))["formatter"]
    expected = record["archives"][system]["sha256"]
    digest = hashlib.sha256(Path(archive).read_bytes()).hexdigest()
    if digest != expected:
        raise ValueError("Formatter archive differs from tools.json: " + digest)
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(archive, output)


if __name__ == "__main__":
    if sys.argv[1] == "--verify":
        verify(*sys.argv[2:])
    else:
        package(*sys.argv[1:])
