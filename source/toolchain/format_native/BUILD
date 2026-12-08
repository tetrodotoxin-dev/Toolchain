# Copyright (c) 2023-present Matt Kaes and contributors

load("@llvm_development//:settings.bzl", "LLVM_DEVELOPMENT", "LLVM_LIBRARIES")
load("@rules_cc//cc:cc_binary.bzl", "cc_binary")
load("@rules_cc//cc:cc_library.bzl", "cc_library")
load(":pch.bzl", "formatter_pch")

package(default_visibility = ["//visibility:public"])

formatter_pch(
    name = "pch",
    source = "pch.cpp",
    header = "pch.hpp",
    copts = ["/imsvc" + LLVM_DEVELOPMENT + "/include", "/MT"],
    target_compatible_with = ["@platforms//os:windows"],
)

cc_library(
    name = "analysis",
    srcs = ["analysis.cpp", "callbacks.cpp", "callbacks.hpp", "conditions.cpp", "conditions.hpp", "directives.cpp", "directives.hpp", "forbidden.cpp", "forbidden.hpp", "paragraphs.cpp", "paragraphs.hpp", "pch.hpp", "types.cpp", "types.hpp"],
    hdrs = ["analysis.hpp", "report.hpp"],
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

cc_binary(
    name = "format_native",
    srcs = glob(["*.cpp", "*.hpp"], exclude = [
        "analysis.cpp",
        "analysis.hpp",
        "callbacks.cpp",
        "callbacks.hpp",
        "conditions.cpp",
        "conditions.hpp",
        "directives.cpp",
        "directives.hpp",
        "forbidden.cpp",
        "forbidden.hpp",
        "paragraphs.cpp",
        "paragraphs.hpp",
        "types.cpp",
        "types.hpp",
        "report.hpp",
        "pch.cpp",
        "pch.hpp",
    ]),
    deps = [":analysis"],
    includes = ["../.."],
    copts = ["/imsvc" + LLVM_DEVELOPMENT + "/include", "/MT"],
    linkopts = [
        "/LIBPATH:" + LLVM_DEVELOPMENT + "/lib",
        "ntdll.lib",
        "version.lib",
    ] + LLVM_LIBRARIES,
    data = [
        "//source/bazel:rules/.clang-format",
        "@llvm_development//:files",
    ],
    tags = ["manual"],
    target_compatible_with = ["@platforms//os:windows"],
)

filegroup(
    name = "sources",
    srcs = glob(["*.cpp", "*.hpp"]) + ["BUILD", "pch.bzl"],
)
