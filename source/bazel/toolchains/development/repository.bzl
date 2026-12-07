# Copyright (c) 2023-present Matt Kaes and contributors

"""Expose the shared LLVM development installation to Toolchain source tools."""

load("//source/bazel:toolchains/installation.bzl", "component", "description")

def _development(ctx):
    record = description(ctx)["components"]["llvm_development"]
    manifest = ctx.path(record["path"] + "/libraries.txt")
    libraries = ctx.read(manifest).splitlines() if manifest.exists else []
    ctx.file(
        "settings.bzl",
        "LLVM_DEVELOPMENT = " + repr(record["path"]) + "\n" +
        "LLVM_LIBRARIES = " + repr(libraries) + "\n",
    )
    ctx.file("BUILD.bazel", component(ctx, "LLVM Development", record) + 'exports_files(["settings.bzl"])\n')

llvm_development = repository_rule(
    implementation = _development,
    environ = ["TETRO_TOOLCHAIN_ROOT", "LOCALAPPDATA", "XDG_DATA_HOME"],
)
