# Copyright (c) 2023-present Matt Kaes and contributors

load("@host_tools//:settings.bzl", "HOST_SYSTEM")
load("@llvm_development//:settings.bzl", "PCRE2")
load("@rules_cc//cc:cc_binary.bzl", "cc_binary")
load("@rules_cc//cc:cc_library.bzl", "cc_library")
load(":configuration.bzl", "NATIVE_COPTS", "NATIVE_LINKOPTS", "NATIVE_OS")
load(":pch.bzl", "formatter_pch")

package(default_visibility = ["//visibility:public"])

cc_library(
    name = "comments",
    srcs = glob(["comments/*.cpp"]),
    hdrs = glob(["comments/*.hpp"]),
    additional_compiler_inputs = ["@llvm_development//:matcher"],
    copts = NATIVE_COPTS + [("/imsvc" if HOST_SYSTEM == "windows" else "-isystem") + PCRE2 + "/include"],
    includes = ["../.."],
    linkopts = [PCRE2 + ("/lib/pcre2-8-static.lib" if HOST_SYSTEM == "windows" else "/lib/libpcre2-8.a")],
    target_compatible_with = [NATIVE_OS],
)

formatter_pch(
    name = "pch",
    copts = NATIVE_COPTS,
    header = "pch.hpp",
    source = "pch.cpp",
    target_compatible_with = [NATIVE_OS],
)

_ANALYSIS_SOURCES = [
    "aliases.cpp",
    "aliases.hpp",
    "analysis.cpp",
    "callbacks.cpp",
    "callbacks.hpp",
    "commands.cpp",
    "conditions.cpp",
    "conditions.hpp",
    "directives.cpp",
    "directives.hpp",
    "forbidden.cpp",
    "forbidden.hpp",
    "initializers.cpp",
    "initializers.hpp",
    "memory.cpp",
    "memory.hpp",
    "ownership.cpp",
    "paragraphs.cpp",
    "paragraphs.hpp",
    "pch.hpp",
    "returns.cpp",
    "returns.hpp",
    "structure.cpp",
    "structure.hpp",
    "types.cpp",
    "types.hpp",
] + glob(
    [
        "policy/*.cpp",
        "policy/*.hpp",
    ],
    exclude = ["policy/tokens.hpp"],
)

_ANALYSIS_HEADERS = [
    "analysis.hpp",
    "commands.hpp",
    "ownership.hpp",
    "policy/tokens.hpp",
    "report.hpp",
]

cc_library(
    name = "analysis",
    srcs = _ANALYSIS_SOURCES,
    hdrs = _ANALYSIS_HEADERS,
    additional_compiler_inputs = [
        ":pch",
        "@llvm_development//:files",
    ],
    copts = NATIVE_COPTS + [
        "/Yutoolchain/format_native/pch.hpp",
        "/FItoolchain/format_native/pch.hpp",
        "/Fp$(location :pch)",
    ] if HOST_SYSTEM == "windows" else NATIVE_COPTS + [
        "-include-pch",
        "$(location :pch)",
        "-include",
        "toolchain/format_native/pch.hpp",
    ],
    includes = ["../.."],
    target_compatible_with = [NATIVE_OS],
    deps = [":comments"],
)

cc_library(
    name = "frontend",
    srcs = glob(
        [
            "*.cpp",
            "*.hpp",
        ],
        exclude = _ANALYSIS_SOURCES + _ANALYSIS_HEADERS + [
            "pch.cpp",
            "main.cpp",
        ],
    ),
    copts = NATIVE_COPTS,
    includes = ["../.."],
    target_compatible_with = [NATIVE_OS],
    deps = [":analysis"],
)

cc_binary(
    name = "format_native",
    srcs = ["main.cpp"],
    copts = NATIVE_COPTS,
    data = [
        "//source/bazel:rules/.clang-format",
        "@llvm_development//:files",
    ],
    linkopts = NATIVE_LINKOPTS,
    tags = ["manual"],
    target_compatible_with = [NATIVE_OS],
    deps = [":frontend"],
)

filegroup(
    name = "sources",
    srcs = glob([
        "**/*.cpp",
        "**/*.hpp",
    ]) + [
        "BUILD",
        "configuration.bzl",
        "pch.bzl",
    ],
)
