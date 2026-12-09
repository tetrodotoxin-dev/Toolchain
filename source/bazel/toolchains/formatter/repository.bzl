# Copyright (c) 2023-present Matt Kaes and contributors

"""Expose the installed formatter without importing its development toolchain."""

load("//source/bazel:toolchains/installation.bzl", "component", "description")

def _formatter(ctx):
    info = description(ctx)
    record = info["components"].get("formatter")
    if not record:
        ctx.file("settings.bzl", 'FORMAT_NATIVE = ""\n')
        ctx.file("BUILD.bazel", 'package(default_visibility = ["//visibility:public"])\nfilegroup(name = "files")\n')
        return

    suffix = ".exe" if info["system"] == "windows" else ""
    ctx.file("settings.bzl", "FORMAT_NATIVE = " + repr(record["path"] + "/bin/format_native" + suffix) + "\n")
    ctx.file("BUILD.bazel", component(ctx, "Native Formatter", record) + 'exports_files(["settings.bzl"])\n')

formatter_tools = repository_rule(
    implementation = _formatter,
    environ = ["TETRO_TOOLCHAIN_ROOT", "LOCALAPPDATA", "XDG_DATA_HOME"],
)
