# Copyright (c) 2023-present Matt Kaes and contributors

"""Public build declarations for Toolchain consumers."""

load("@rules_cc//cc:cc_binary.bzl", _cc_binary = "cc_binary")
load("@rules_cc//cc:cc_library.bzl", _cc_library = "cc_library")
load(
    "//source/bazel:package.bzl",
    _archive = "package_release",
    _package = "package",
    _sdk = "sdk",
)
load("//source/bazel:rules/format.bzl", _format = "format")
load(
    "//source/bazel:rules/library.bzl",
    _LINUX = "LINUX",
    _WEB = "WEB",
    _WINDOWS = "WINDOWS",
    _library = "library",
)
load(
    "//source/bazel:rules/project.bzl",
    _binary = "binary",
    _component = "component",
    _project = "project",
)
load("//source/bazel:rules/setup.bzl", _setup = "setup")
load("//source/bazel:rules/validation.bzl", _validation = "validation")

LINUX = _LINUX
cc_binary = _cc_binary
cc_library = _cc_library
WEB = _WEB
WINDOWS = _WINDOWS
library = _library
binary = _binary
component = _component
project = _project
package = _package
archive = _archive
sdk = _sdk
format = _format
validation = _validation
setup = _setup
vscode = _setup
