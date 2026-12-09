# Copyright (c) 2023-present Matt Kaes and contributors

load("@llvm_development//:settings.bzl", "LLVM_DEVELOPMENT", "LLVM_LIBRARIES", "PCRE2")
load("@rules_cc//cc:cc_binary.bzl", "cc_binary")
load("@rules_cc//cc:cc_library.bzl", "cc_library")
load(":pch.bzl", "formatter_pch")

package(default_visibility = ["//visibility:public"])

cc_library(
    name = "comments",
    srcs = glob(["comments/*.cpp"]),
    hdrs = glob(["comments/*.hpp"]),
    includes = ["../.."],
    copts = ["/imsvc" + LLVM_DEVELOPMENT + "/include", "/imsvc" + PCRE2 + "/include", "/MT"],
    additional_compiler_inputs = ["@llvm_development//:matcher"],
    linkopts = [PCRE2 + "/lib/pcre2-8-static.lib"],
    target_compatible_with = ["@platforms//os:windows"],
)

formatter_pch(
    name = "pch",
    source = "pch.cpp",
    header = "pch.hpp",
    copts = ["/imsvc" + LLVM_DEVELOPMENT + "/include", "/MT"],
    target_compatible_with = ["@platforms//os:windows"],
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
] + glob(["policy/*.cpp", "policy/*.hpp"], exclude = ["policy/tokens.hpp"])

_ANALYSIS_HEADERS = [
    "analysis.hpp",
    "commands.hpp",
    "ownership.hpp",
    "policy/tokens.hpp",
    "report.hpp",
]

cc_library(
    name = "analysis",
    deps = [":comments"],
    srcs = _ANALYSIS_SOURCES,
    hdrs = _ANALYSIS_HEADERS,
    includes = ["../.."],
    copts = [
        "/imsvc" + LLVM_DEVELOPMENT + "/include",
        "/MT",
        "/Yutoolchain/format_native/pch.hpp",
        "/FItoolchain/format_native/pch.hpp",
        "/Fp$(location :pch)",
    ],
    additional_compiler_inputs = [":pch", "@llvm_development//:files"],
    target_compatible_with = ["@platforms//os:windows"],
)

cc_library(
    name = "frontend",
    srcs = glob(
        ["*.cpp", "*.hpp"],
        exclude = _ANALYSIS_SOURCES + _ANALYSIS_HEADERS + ["pch.cpp", "main.cpp"],
    ),
    deps = [":analysis"],
    includes = ["../.."],
    copts = ["/imsvc" + LLVM_DEVELOPMENT + "/include", "/MT"],
    target_compatible_with = ["@platforms//os:windows"],
)

cc_binary(
    name = "format_native",
    srcs = ["main.cpp"],
    deps = [":frontend"],
    copts = ["/MT"],
    linkopts = [
        "/LIBPATH:" + LLVM_DEVELOPMENT + "/lib",
        "ntdll.lib",
        "version.lib",
    ] + LLVM_LIBRARIES,
    data = [
        "//:_format_commands",
        "//source/bazel:rules/.clang-format",
        "@llvm_development//:files",
    ],
    tags = ["manual"],
    target_compatible_with = ["@platforms//os:windows"],
)

filegroup(
    name = "sources",
    srcs = glob(["**/*.cpp", "**/*.hpp"]) + ["BUILD", "pch.bzl"],
)
