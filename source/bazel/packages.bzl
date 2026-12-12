# Copyright (c) 2023-present Matt Kaes and contributors

"""Resolve portable project descriptors and expose their SDKs through @packages.

Every root owns TETRO.project with its name, exact release version and compact
dependency table. Release descriptors use the same form. Downloaded descriptors
and checksum manifests retain their digests in Bazel's lockfile; SDK archives
are verified against those manifests when their repositories are acquired.
Shared components use @packages//<project>:<component>; static components use
@packages//<project>/static:<component>. GitHub coordinates are case insensitive.
The mirror environment variable is an explicit acquisition source for local
validation; it preserves the same descriptor and checksum contract.
"""

load(":sdk.bzl", "sdk_repository")
load(":toolchains/platforms.bzl", "PLATFORMS")

_NAME_CHARACTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-"
_VERSION_CHARACTERS = _NAME_CHARACTERS + "+"

def _token(value, characters):
    return type(value) == "string" and value and value not in [".", ".."] and all([
        letter in characters for letter in value.elems()
    ])

def _identity(value, origin):
    if type(value) != "dict":
        fail(origin + " must contain a project object")

    for key in ["name", "version"]:
        text = value.get(key)
        characters = _NAME_CHARACTERS if key == "name" else _VERSION_CHARACTERS
        if not _token(text, characters):
            fail(origin + " requires a valid string " + key)

    if type(value.get("dependencies")) != "dict":
        fail(origin + " requires a dependencies object")

    return value

def _dependencies(value, origin):
    result = {}
    if type(value) != "dict":
        fail(origin + " dependencies must be an object")

    for host, owners in value.items():
        if host != "github.com":
            fail("Unsupported package host: " + host)

        if type(owners) != "dict":
            fail(origin + " package owners must be an object")

        for owner, repositories in owners.items():
            if type(repositories) != "dict":
                fail(origin + " package repositories must be an object")

            for repository, version in repositories.items():
                for part in [owner, repository]:
                    if not _token(part, _NAME_CHARACTERS):
                        fail("Invalid package coordinate: " + str(part))

                if not _token(version, _VERSION_CHARACTERS):
                    fail("Package versions must be exact version strings: " + str(version))

                coordinate = host + "/" + owner.lower() + "/" + repository.lower()
                if coordinate in result and result[coordinate] != version:
                    fail("Conflicting package versions for " + coordinate + " in " + origin)

                result[coordinate] = version

    return result

def _download(ctx, url, facts):
    output = "metadata_" + str(len(facts))
    result = ctx.download(
        url = url,
        output = output,
        sha256 = ctx.facts.get(url, ""),
        canonical_id = url,
    )
    facts[url] = result.sha256
    return ctx.read(output)

def _release_url(coordinate, version, mirror):
    if mirror:
        return mirror.rstrip("/") + "/" + coordinate + "/" + version + "/"

    return "https://" + coordinate + "/releases/download/v" + version + "/"

def _checksums(content, name, version):
    prefix = name + "-" + version + "-"
    result = {}
    for line in content.splitlines():
        fields = [field for field in line.replace("\t", " ").split(" ") if field]
        if not fields:
            continue

        if len(fields) != 2 or len(fields[0]) != 64 or any([
            letter not in "0123456789abcdef" for letter in fields[0].elems()
        ]):
            fail("Invalid checksum record for " + name + ": " + line)

        filename = fields[1].removeprefix("*")
        if not filename.startswith(prefix) or not filename.endswith(".zip"):
            fail("Checksum filename disagrees with the selected release: " + filename)

        key = filename[len(prefix):-4]
        if key in result:
            fail("Repeated archive checksum: " + filename)

        result[key] = fields[0]

    if "headers" not in result:
        fail("Release has no headers archive: " + name)

    return result

def _project(ctx):
    descriptor = json.decode(ctx.attr.descriptor)
    ctx.file("BUILD.bazel", 'exports_files(["project.bzl"])\n')
    ctx.file(
        "project.bzl",
        "NAME = " + repr(descriptor["name"]) + "\n" +
        "VERSION = " + repr(descriptor["version"]) + "\n",
    )

_project_repository = repository_rule(
    implementation = _project,
    attrs = {"descriptor": attr.string(mandatory = True)},
)

def _hub(ctx):
    ctx.file("BUILD.bazel", "")
    for inventory, record in ctx.attr.repositories.items():
        release = json.decode(record)
        names = json.decode(ctx.read(inventory))
        declarations = [
            'load("@rules_cc//cc:cc_library.bzl", "cc_library")',
            'package(default_visibility = ["//visibility:public"])',
            'cc_library(name = "_sdk_abi_empty")',
        ]
        declarations.extend([
            "alias(name = " + repr(name) + ", actual = " + repr(str(inventory.same_package_label(name))) + ")"
            for name in names
        ])
        # Each SDK component has an ABI projection for dependency discovery.
        # A component without an ABI contributes an empty interface, including
        # when consuming an SDK published before ABI targets were introduced.
        for name in names:
            if not name.endswith("_abi"):
                companion = name + "_abi"
                actual = str(inventory.same_package_label(companion)) if companion in names else ":_sdk_abi_empty"
                declarations.append("alias(name = " + repr("_sdk_abi_" + name) + ", actual = " + repr(actual) + ")")
        content = "\n".join(declarations) + "\n"
        directory = release["name"] + ("/static" if release["linkage"] == "static" else "")
        ctx.file(directory + "/BUILD.bazel", content)

_hub_repository = repository_rule(
    implementation = _hub,
    attrs = {"repositories": attr.label_keyed_string_dict()},
)

def _packages(ctx):
    descriptor = _identity(json.decode(ctx.read(Label("@@//:TETRO.project"))), "TETRO.project")
    _project_repository(name = "tetro_project", descriptor = json.encode(descriptor))
    direct = _dependencies(descriptor["dependencies"], "TETRO.project")
    queue = [
        (coordinate, version, "TETRO.project")
        for coordinate, version in sorted(direct.items())
    ]
    releases = {}
    facts = {}
    aliases = {}
    mirror = ctx.getenv("TETRO_PACKAGE_MIRROR", "")

    # Discovery indexes an expanding queue. Recording each coordinate before
    # following its edges makes repeated dependencies finite and compares pins
    # at the point where both paths become known.
    for index in range(4096):
        if index >= len(queue):
            break

        coordinate, version, parent = queue[index]
        if coordinate in releases:
            previous = releases[coordinate]
            if previous["version"] != version:
                fail("Conflicting package versions for " + coordinate + ": " + previous["version"] + " from " + previous["parent"] + ", " + version + " from " + parent)

            continue

        base = _release_url(coordinate, version, mirror)
        project = _identity(json.decode(_download(ctx, base + "TETRO.project", facts)), coordinate)
        if project["version"] != version:
            fail("Project version disagrees with its selected release: " + coordinate)

        name = project["name"]
        if name in aliases and aliases[name] != coordinate:
            fail("Package target name is ambiguous: " + name + " from " + aliases[name] + " and " + coordinate)

        aliases[name] = coordinate
        archives = _checksums(_download(ctx, base + name + "-" + version + "-sha256.txt", facts), name, version)
        dependencies = _dependencies(project["dependencies"], coordinate)
        releases[coordinate] = {
            "name": name,
            "version": version,
            "parent": parent,
            "archives": archives,
            "url": base,
            "dependencies": dependencies,
        }
        queue.extend([
            (dependency, pin, parent + " -> " + coordinate + "@" + version)
            for dependency, pin in sorted(dependencies.items())
        ])
    if len(queue) > 4096:
        fail("Package dependency discovery exceeds 4096 records")

    ordered = []
    for _ in range(len(releases)):
        ready = [
            coordinate
            for coordinate, release in sorted(releases.items())
            if coordinate not in ordered and all([
                dependency in ordered for dependency in release["dependencies"]
            ])
        ]
        if not ready:
            fail("Package dependency graph contains a cycle")

        ordered.extend(ready)
        if len(ordered) == len(releases):
            break

    repositories = {}
    inventories = {}
    used_names = {}
    for coordinate in ordered:
        release = releases[coordinate]
        stem = "sdk_" + coordinate.replace("/", "_").replace(".", "_").replace("-", "_")
        variants = [
            linkage for linkage in ["shared", "static"]
            if any([platform + "-" + linkage in release["archives"] for platform in PLATFORMS])
        ]
        if not variants:
            fail("Package has no supported SDK library variants: " + coordinate)

        for linkage in variants:
            name = stem + "_" + linkage
            if name in used_names:
                fail("Package repository names collide: " + coordinate + " and " + used_names[name])

            used_names[name] = coordinate
            label = "@" + name + "//:targets.json"
            repositories[label] = coordinate + "|" + linkage
            inventories[label] = json.encode({
                "name": release["name"],
                "linkage": linkage,
            })

    reachable = {}
    for coordinate in ordered:
        closure = {}
        for dependency in releases[coordinate]["dependencies"]:
            closure[dependency] = True
            closure.update(reachable[dependency])
        reachable[coordinate] = closure

    for label, identity in repositories.items():
        coordinate, linkage = identity.rsplit("|", 1)
        release = releases[coordinate]
        urls = {
            key: release["url"] + release["name"] + "-" + release["version"] + "-" + key + ".zip"
            for key in release["archives"]
        }
        dependencies = {
            label: key for label, key in repositories.items()
            if key.rsplit("|", 1)[0] in reachable[coordinate]
        }
        sdk_repository(
            name = label[1:].split("//", 1)[0],
            library = release["name"],
            project = coordinate.split("/")[-1],
            coordinate = coordinate,
            linkage = linkage,
            version = release["version"],
            archives = release["archives"],
            urls = urls,
            repositories = dependencies,
        )

    _hub_repository(name = "packages", repositories = inventories)
    return ctx.extension_metadata(
        facts = facts,
    )

packages = module_extension(implementation = _packages)
