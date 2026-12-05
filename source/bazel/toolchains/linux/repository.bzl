# Copyright (c) 2023-present Matt Kaes and contributors

"""Bind the installed Linux sysroot through its immutable identity."""

load("//source/bazel:toolchains/installation.bzl", "component")

GCC_DIRECTORY = "usr/lib/gcc/x86_64-linux-gnu/11"

def _sdk(ctx):
    info = json.decode(ctx.read(Label("@host_tools//:installation.json")))
    build = component(ctx, "Linux SDK", info["components"]["linux"])
    ctx.file("BUILD.bazel", build + 'alias(name = "compiler", actual = ":files")\nalias(name = "linker", actual = ":files")\n')

linux_sdk = repository_rule(implementation = _sdk)
