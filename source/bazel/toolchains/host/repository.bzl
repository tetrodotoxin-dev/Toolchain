# Copyright (c) 2023-present Matt Kaes and contributors

"""Describe installed host tools without fetching or enumerating SDK trees."""

load("//source/bazel:toolchains/installation.bzl", "component", "description")

def _host(ctx):
    info = description(ctx)
    info["overrides"] = {
        "llvm": ctx.os.environ.get("BAZEL_LLVM", ""),
        "windows": ctx.os.environ.get("TETRO_WINDOWS_SDK", ""),
    }
    record = info["components"]["llvm"]
    root = record["path"]
    override = ctx.os.environ.get("BAZEL_LLVM")
    suffix = ".exe" if info["system"] == "windows" else ""
    if override:
        root = str(ctx.path(override)).replace("\\", "/")
        resource = ctx.execute([root + "/bin/clang++" + suffix, "-print-resource-dir"])
        if resource.return_code:
            fail(resource.stderr)
        include = resource.stdout.strip().replace("\\", "/") + "/include"
        for header in ["stddef.h", "immintrin.h"]:
            if not ctx.path(include + "/" + header).exists:
                fail("LLVM installation is missing builtin header " + include + "/" + header)
        ctx.symlink(root, "development")
        build = 'package(default_visibility = ["//visibility:public"])\nfilegroup(name = "files", srcs = glob(["development/**"]))\n'
    else:
        include = root + "/lib/clang/" + record["resource"] + "/include"
        build = component(ctx, "LLVM", record)
    values = {"HOST_SYSTEM": info["system"], "RESOURCE_INCLUDE": include}
    values["DEVELOPMENT_INCLUDES"] = [
        info["components"][name]["path"] + "/include"
        for name in ["llvm_development", "pcre2"]
    ]
    for name, executable in {
        "CXX": "clang++",
        "CLANG": "clang-cl",
        "CLANG_FORMAT": "clang-format",
        "CPP": "clang-cpp",
        "LINKER": "lld-link",
        "ELF_LINKER": "ld.lld",
        "WASM_LINKER": "wasm-ld",
        "ARCHIVER": "llvm-lib",
        "AR": "llvm-ar",
        "NM": "llvm-nm",
        "OBJDUMP": "llvm-objdump",
        "STRIP": "llvm-strip",
        "COV": "llvm-cov",
    }.items():
        values[name] = root + "/bin/" + executable + suffix
    for name, key in {"LINUX_SDK": "linux", "WINDOWS_SDK": "windows", "WEB_SDK": "web", "NODE_SDK": "node"}.items():
        values[name] = info["components"][key]["path"]
    if ctx.os.environ.get("TETRO_WINDOWS_SDK"):
        repository = Label("@windows_sdk//:files").workspace_root.split("/")[-1]
        values["WINDOWS_SDK"] = str(ctx.path(".").dirname.get_child(repository)).replace("\\", "/")
    if override and not ctx.path(values["ARCHIVER"]).exists:
        ctx.symlink(root + "/bin/llvm-ar" + suffix, "llvm-lib" + suffix)
        values["ARCHIVER"] = str(ctx.path("llvm-lib" + suffix)).replace("\\", "/")
    values["WEB_RESOURCE"] = info["components"]["web"]["resource"]
    values["NODE"] = values["NODE_SDK"] + ("/node.exe" if suffix else "/bin/node")
    python = ctx.path(Label("@host_python//:BUILD.bazel")).dirname.get_child("python" + suffix)
    values["PYTHON"] = str(python).replace("\\", "/")
    values["PATH"] = root + "/bin"
    values["TEMP"] = ctx.os.environ.get("TEMP", "/tmp")
    ctx.file("settings.bzl", "\n".join([name + " = " + repr(value) for name, value in values.items()]) + "\n")
    ctx.file("installation.json", json.encode(info))
    ctx.file("BUILD.bazel", build + 'exports_files(["settings.bzl", "installation.json"])\n')

host_tools = repository_rule(
    implementation = _host,
    environ = ["TETRO_TOOLCHAIN_ROOT", "LOCALAPPDATA", "XDG_DATA_HOME", "BAZEL_LLVM", "TETRO_WINDOWS_SDK", "TEMP"],
)
