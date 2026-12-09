# Copyright (c) 2023-present Matt Kaes and contributors
load("//source/bazel:toolchains/cc.bzl", "toolchains")
load("//source/bazel:rules/compilation.bzl", "compilation_database")
load("//source/bazel:rules/format_python.bzl", "format_python")
load("//source/bazel:rules/formatter_archive.bzl", "formatter_archive", "formatter_distribution")
load("@tetro_project//:project.bzl", "VERSION")
load("//validation/integration:candidate.bzl", "candidate_snapshot")
load(":defs.bzl", "format", "sdk", "setup", "validation")

package(default_visibility = ["//visibility:public"])

exports_files(
    [
        ".bazelrc",
        "defs.bzl",
    ],
)

toolchains()

format()
format_python()
alias(name = "format_native", actual = "//source/toolchain/format_native:format_native")

formatter_archive(
    name = "_formatter_archive",
    binary = ":format_native",
    version = VERSION,
    tags = ["manual"],
)

formatter_distribution(
    name = "_formatter_distribution",
    archive = ":_formatter_archive",
    tags = ["manual"],
)

compilation_database(
    name = "_format_commands",
    targets = [
        "//source/toolchain/format_native:analysis",
        "//source/toolchain/format_native:frontend",
    ],
)

sdk(archives = [":_formatter_distribution"], tags = ["manual"])

validation(
    benchmark_data = ["//validation/integration:validation_benchmark_data"],
    test_data = ["//validation/integration:validation_test_data"],
    deps = [],
)

setup()

# The external-consumer test needs the live Starlark changes before they form a
# clean Git snapshot. This private archive is test input and never a release.
candidate_snapshot()
