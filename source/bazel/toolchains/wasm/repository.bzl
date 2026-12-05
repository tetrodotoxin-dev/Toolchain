# Copyright (c) 2023-present Matt Kaes and contributors

"""Bind the shared Emscripten and Node installations by identity."""

load("//source/bazel:toolchains/installation.bzl", "component", "ready")

def _record(ctx, name):
    return json.decode(ctx.read(Label("@host_tools//:installation.json")))["components"][name]

def _sysroot(ctx):
    build = component(ctx, "Web SDK", _record(ctx, "web"))
    ctx.file("BUILD.bazel", build + 'alias(name = "headers", actual = ":files")\n')

emscripten_sysroot = repository_rule(implementation = _sysroot)

def _sdk(ctx):
    record = _record(ctx, "web")
    component(ctx, "Web SDK", record)
    ctx.template("BUILD.bazel", ctx.attr._build, substitutions = {"__INSTALLED__": repr(ready(ctx, record))})

emscripten_sdk = repository_rule(
    implementation = _sdk,
    attrs = {"_build": attr.label(default = Label("//source/bazel:toolchains/wasm/sdk.build"))},
)

def _node(ctx):
    record = _record(ctx, "node")
    build = component(ctx, "Node", record)
    program = "node.exe" if "windows" in ctx.os.name.lower() else "bin/node"
    if ctx.path(record["path"] + "/installation.json").exists:
        ctx.symlink(record["path"] + "/" + program, program)
    else:
        ctx.file(program, "")
    ctx.file("BUILD.bazel", build + 'installed(name = "node", ready = ' + repr(ready(ctx, record)) + ', component = "Node", srcs = [' + repr(program) + "])\n")

emscripten_node = repository_rule(implementation = _node)
