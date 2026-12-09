# Copyright (c) 2023-present Matt Kaes and contributors

"""Expose installation identities without enumerating installed SDK contents."""

def description(ctx):
    python = ctx.path(Label("@host_python//:BUILD.bazel")).dirname.get_child(
        "python.exe" if "windows" in ctx.os.name.lower() else "python",
    )
    script = ctx.path(Label("//source:sdk/installation.py"))
    for name in ["installation.py", "tools.json", "linux.json", "windows.json"]:
        ctx.watch(Label("//source:sdk/" + name))
    result = ctx.execute([python, "-I", "-B", script])
    if result.return_code:
        fail(result.stderr)
    return json.decode(result.stdout)

def ready(ctx, record):
    marker = ctx.path(record["path"] + "/installation.identity")
    ctx.watch(marker)
    return marker.exists and ctx.read(marker).strip() == record["identity"]

def component(ctx, name, record):
    available = ready(ctx, record)
    ctx.file("installation.identity", record["identity"] + "\n")
    return """load("@tetro_toolchain//source/bazel:toolchains/installation.bzl", "installed")
package(default_visibility = ["//visibility:public"])
installed(name = "files", ready = %s, component = %s, srcs = ["installation.identity"])
""" % (repr(available), repr(name))

def _installed(ctx):
    if not ctx.attr.ready:
        target = {"Linux SDK": "linux", "Windows SDK": "windows", "Web SDK": "web", "Node": "web"}.get(ctx.attr.component)
        command = "bazel run :setup" + (" -- --target " + target if target else "")
        if ctx.attr.component in ("LLVM Development", "PCRE2"):
            command += " -- --development"
        fail("Toolchain " + ctx.attr.component + " is not installed. Run `" + command + "`.")
    return [DefaultInfo(files = depset(ctx.files.srcs))]

installed = rule(
    implementation = _installed,
    attrs = {
        "ready": attr.bool(),
        "component": attr.string(),
        "srcs": attr.label_list(allow_files = True),
    },
)
