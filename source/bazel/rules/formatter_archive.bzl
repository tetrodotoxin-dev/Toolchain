# Copyright (c) 2023-present Matt Kaes and contributors

"""Package the host formatter independently of compiler and SDK installations."""

load("@host_tools//:settings.bzl", "HOST_SYSTEM", "PYTHON")
load("@llvm_development//:settings.bzl", "LLVM_DEVELOPMENT", "PCRE2")

# buildifier: disable=unused-variable
def _release(settings, attr):
    return {
        "//command_line_option:compilation_mode": "opt",
        "//command_line_option:strip": "always",
        "//command_line_option:platforms": ["@bazel_tools//tools:host_platform"],
    }

_release_configuration = transition(
    implementation = _release,
    inputs = [],
    outputs = ["//command_line_option:compilation_mode", "//command_line_option:strip", "//command_line_option:platforms"],
)

def _archive(ctx):
    output = ctx.actions.declare_file("toolchain-" + ctx.attr.version + "-formatter-" + HOST_SYSTEM + "-x86_64.zip")
    checksums = ctx.actions.declare_file(ctx.label.name + ".sha256")
    ctx.actions.run(
        executable = PYTHON,
        arguments = [ctx.file._writer.path, output.path, checksums.path, ctx.file.binary.path, ctx.file.style.path, ctx.file.license.path, ctx.file.llvm_license.path, PCRE2, LLVM_DEVELOPMENT] + [file.path for file in ctx.files._editor],
        inputs = [ctx.file._writer, ctx.file.binary, ctx.file.style, ctx.file.license, ctx.file.llvm_license] + ctx.files._matcher + ctx.files._development + ctx.files._editor,
        outputs = [output, checksums],
        mnemonic = "FormatterArchive",
        progress_message = "Packaging the native formatter for " + HOST_SYSTEM,
    )
    return [DefaultInfo(files = depset([output])), OutputGroupInfo(checksums = depset([checksums]))]

formatter_archive = rule(
    implementation = _archive,
    attrs = {
        "binary": attr.label(mandatory = True, allow_single_file = True, cfg = _release_configuration),
        "version": attr.string(mandatory = True),
        "style": attr.label(default = Label("//source/bazel:rules/.clang-format"), allow_single_file = True),
        "license": attr.label(default = Label("//:LICENSE"), allow_single_file = True),
        "llvm_license": attr.label(default = Label("//source:sdk/licenses/LLVM.txt"), allow_single_file = True),
        "_matcher": attr.label(default = Label("@llvm_development//:matcher")),
        "_development": attr.label(default = Label("@llvm_development//:files")),
        "_editor": attr.label_list(default = [Label("//source/vscode:formatter/" + name) for name in ["package.json", "client.js", "extension.js"]], allow_files = True),
        "_writer": attr.label(default = Label("//source:sdk/formatter.py"), allow_single_file = True),
        "_allowlist_function_transition": attr.label(default = "@bazel_tools//tools/allowlists/function_transition_allowlist"),
    },
)

def _distribution(ctx):
    output = ctx.actions.declare_file(ctx.label.name + "/" + ctx.file.archive.basename)
    ctx.actions.run(
        executable = PYTHON,
        arguments = [ctx.file._writer.path, "--verify", ctx.file.archive.path, ctx.file._catalog.path, HOST_SYSTEM, output.path],
        inputs = [ctx.file._writer, ctx.file.archive, ctx.file._catalog],
        outputs = [output],
        mnemonic = "VerifyFormatterArchive",
        progress_message = "Checking the formatter archive against its installation pin",
    )
    return [DefaultInfo(files = depset([output]))]

formatter_distribution = rule(
    implementation = _distribution,
    attrs = {
        "archive": attr.label(mandatory = True, allow_single_file = True),
        "_catalog": attr.label(default = Label("//source:sdk/tools.json"), allow_single_file = True),
        "_writer": attr.label(default = Label("//source:sdk/formatter.py"), allow_single_file = True),
    },
)
