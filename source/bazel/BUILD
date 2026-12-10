# Copyright (c) 2023-present Matt Kaes and contributors

package(default_visibility = ["//visibility:public"])

exports_files(
    glob(
        [
            "**/*.build",
            "**/*.bzl",
            "**/*.py",
            "**/*.sh",
            "**/*.tpl",
        ],
    ) + [
        "bootstrap.MODULE.bazel",
        "rules/.clang-format",
        "toolchains/windows/utf8.manifest",
    ],
)

filegroup(
    name = "sources",
    srcs = glob(
        [
            "**/*.build",
            "**/*.bzl",
            "**/*.py",
            "**/*.sh",
            "**/*.tpl",
        ],
    ) + [
        "BUILD",
        "bootstrap.MODULE.bazel",
        "rules/.clang-format",
        "toolchains/windows/utf8.manifest",
    ],
)
