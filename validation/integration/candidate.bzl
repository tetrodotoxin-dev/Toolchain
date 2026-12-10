# Copyright (c) 2023-present Matt Kaes and contributors

"""Build a private current-worktree archive for external-consumer tests."""

load("@rules_pkg//pkg:tar.bzl", "pkg_tar")
load("@tetro_project//:project.bzl", "NAME", "VERSION")

def candidate_snapshot():
    """Declare the test-only Toolchain archive consumed by sdk.py."""
    template = "validation/data/sdk/toolchain.build.tpl"
    pkg_tar(
        name = "_candidate_snapshot",
        srcs = [
            ".bazelignore",
            ".bazelrc",
            "LICENSE",
            "MODULE.bazel",
            "TETRO.project",
            "defs.bzl",
            "//source:sources",
            # The real source release also contains these fixture headers.
            # Consumers must resolve the imported SDK instead of its lookalikes.
            "//validation/data:source_archive_headers",
            "//validation/data:sdk/toolchain.build.tpl",
        ],
        extension = "tar.gz",
        mode = "0644",
        package_file_name = NAME +
                            "-" +
                            VERSION +
                            "-source.tar.gz",
        remap_paths = {template: "BUILD"},
        strip_prefix = ".",
        tags = ["manual"],
        visibility = ["//validation/integration:__pkg__"],
    )
