# Copyright (c) 2023-present Matt Kaes and contributors

"""Bind installed Windows headers and libraries without enumerating them."""

load("//source:sdk/normalize.bzl", "normalize_sdk")
load("//source/bazel:toolchains/installation.bzl", "component")

def _sdk(ctx):
    source = ctx.os.environ.get("TETRO_WINDOWS_SDK")
    if source:
        root = ctx.path(source)
        crt = sorted(root.get_child("VC/Tools/MSVC").readdir())[-1]
        sdk = root.get_child("Windows Kits/10")
        version = sorted(sdk.get_child("Include").readdir())[-1].basename
        ctx.symlink(crt.get_child("include"), "include/crt")
        for part in ["ucrt", "shared", "um", "winrt"]:
            ctx.symlink(sdk.get_child("Include/" + version + "/" + part), "include/" + part)
        for part, directory in {
            "crt": crt.get_child("lib/x64"),
            "ucrt": sdk.get_child("Lib/" + version + "/ucrt/x64"),
            "um": sdk.get_child("Lib/" + version + "/um/x64"),
        }.items():
            for path in directory.readdir():
                ctx.symlink(path, "lib/" + part + "/" + path.basename.lower())
        normalize_sdk(ctx, "windows", [str(ctx.path(".")).replace("\\", "/")])
        ctx.file("BUILD.bazel", 'package(default_visibility = ["//visibility:public"])\nfilegroup(name = "files", srcs = glob(["include/**", "lib/**"]) + ["case.yaml"])\nfilegroup(name = "runtime")\n')
        return
    info = json.decode(ctx.read(Label("@host_tools//:installation.json")))
    record = info["components"]["windows"]
    build = component(ctx, "Windows SDK", record)
    marker = ctx.path(record["path"] + "/installation.json")
    runtime = []
    if marker.exists:
        installed_record = json.decode(ctx.read(marker))
        for path in installed_record.get("runtime", []):
            ctx.symlink(record["path"] + "/" + path, path)
            runtime.append(path)
    ctx.file("BUILD.bazel", build + 'filegroup(name = "runtime", srcs = ' + repr(runtime) + ")\n")

windows_sdk = repository_rule(implementation = _sdk, environ = ["TETRO_WINDOWS_SDK"])
