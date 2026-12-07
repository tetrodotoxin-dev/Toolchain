# Copyright (c) 2023-present Matt Kaes and contributors

load("@llvm_development//:settings.bzl", "LLVM_DEVELOPMENT", "LLVM_LIBRARIES")
load("@rules_cc//cc:cc_binary.bzl", "cc_binary")

package(default_visibility = ["//visibility:public"])

cc_binary(
    name = "format_native",
    srcs = glob(["*.cpp", "*.hpp"]),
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
    srcs = glob(["*.cpp", "*.hpp"]) + ["BUILD"],
)
