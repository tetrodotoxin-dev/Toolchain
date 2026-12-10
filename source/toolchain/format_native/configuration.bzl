# Copyright (c) 2023-present Matt Kaes and contributors

"""Keep the native formatter's LLVM build boundary shared with its tests."""

load("@host_tools//:settings.bzl", "HOST_SYSTEM")
load("@llvm_development//:settings.bzl", "LLVM_DEVELOPMENT", "LLVM_LIBRARIES")

NATIVE_OS = "@platforms//os:" + HOST_SYSTEM
NATIVE_COPTS = ["/imsvc" + LLVM_DEVELOPMENT + "/include", "/MT"] if HOST_SYSTEM == "windows" else [
    "-isystem" + LLVM_DEVELOPMENT + "/include",
    "-fexceptions",
    "-fPIC",
]
NATIVE_LINKOPTS = [
    "/LIBPATH:" + LLVM_DEVELOPMENT + "/lib",
    "ntdll.lib",
    "version.lib",
] + LLVM_LIBRARIES if HOST_SYSTEM == "windows" else [
    "-Wl,--start-group",
] + [LLVM_DEVELOPMENT + "/lib/" + library for library in LLVM_LIBRARIES] + [
    LLVM_DEVELOPMENT + "/lib/libz.a",
    LLVM_DEVELOPMENT + "/lib/libzstd.a",
    "-Wl,--end-group",
    "-ldl",
    "-lm",
]
