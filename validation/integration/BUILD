load("@host_tools//:settings.bzl", "CXX", "NODE", "OBJDUMP", "RESOURCE_INCLUDE")
load("@rules_cc//cc:cc_binary.bzl", "cc_binary")
load("//source/bazel:package.bzl", "package_release")
load("//source/bazel:rules/compilation.bzl", "compilation_database")
load("//source/toolchain/format_native:configuration.bzl", "NATIVE_COPTS", "NATIVE_LINKOPTS", "NATIVE_OS")
load(":components.bzl", "component_headers")
load(":runner.bzl", "check", "runner")
load(":validation_data.bzl", "validation_data")

package(default_visibility = ["//:__pkg__"])

cc_binary(
    name = "ownership_native",
    testonly = True,
    srcs = ["ownership_native.cpp"],
    copts = NATIVE_COPTS,
    linkopts = NATIVE_LINKOPTS,
    tags = ["manual"],
    target_compatible_with = [NATIVE_OS],
    deps = [
        "//source:headers",
        "//source/toolchain/format_native:frontend",
    ],
)

cc_binary(
    name = "comment_quality_native",
    testonly = True,
    srcs = ["comment_quality_native.cpp"],
    copts = NATIVE_COPTS,
    linkopts = NATIVE_LINKOPTS,
    tags = ["manual"],
    target_compatible_with = [NATIVE_OS],
    deps = [
        "//source:headers",
        "//source/toolchain/format_native:comments",
    ],
)

cc_binary(
    name = "comment_patterns_native",
    testonly = True,
    srcs = ["comment_patterns_native.cpp"],
    copts = NATIVE_COPTS,
    linkopts = NATIVE_LINKOPTS,
    tags = ["manual"],
    target_compatible_with = [NATIVE_OS],
    deps = [
        "//source:headers",
        "//source/toolchain/format_native:comments",
    ],
)

filegroup(
    name = "validation_test_data",
    srcs = ["//validation/data:sdk/archive_consumer.c"],
)

filegroup(
    name = "validation_benchmark_data",
    srcs = ["components.c"],
)

validation_data(
    name = "validation_data",
    testonly = True,
    benchmark_data = ":validation_benchmark_data",
    benchmarks = "//:benchmarks",
    test_data = ":validation_test_data",
    tests = "//:tests",
)

COMPILE_ALLOCATION = check(
    name = "compile_allocation",
    srcs = ["compile_allocation.py"],
    args = [CXX],
)

LLVM = check(
    name = "llvm",
    srcs = ["llvm.py"],
    args = [".bin/bin/$(rootpath //:_candidate_snapshot)"],
    data = [
        "//:_candidate_snapshot",
        "//source:sdk/installation.py",
        "//source:sdk/linux.json",
        "//source:sdk/llvm.py",
        "//source:sdk/llvm_development.py",
        "//source:sdk/normalize.py",
        "//source:sdk/tools.json",
        "//source:sdk/windows.json",
    ],
    tags = ["manual"],
)

INSTALLATION = check(
    name = "installation",
    srcs = ["installation.py"],
    data = [
        "//source:sdk/acquire.py",
        "//source:sdk/installation.py",
        "//source:sdk/llvm.py",
        "//source:sdk/normalize.py",
        "//source:sdk/pcre2.py",
    ],
)

PROJECT = check(
    name = "project",
    srcs = ["project.py"],
    args = [".bin/bin/$(rootpath //:_candidate_snapshot)"],
    data = ["//:_candidate_snapshot"],
    tags = ["manual"],
)

PACKAGES = check(
    name = "packages",
    srcs = ["packages.py"],
    args = [".bin/bin/$(rootpath //:_candidate_snapshot)"],
    data = ["//:_candidate_snapshot"],
    tags = ["manual"],
)

LIFETIME = [
    "lifetime",
    "lifetime_standard_first",
    "lifetime_standard_after",
]

[
    cc_binary(
        name = name,
        testonly = True,
        srcs = ["lifetime.cpp"],
        local_defines = defines,
        deps = ["//source:headers"],
    )
    for name, defines in zip(
        LIFETIME,
        [
            [],
            ["LIFETIME_STANDARD_FIRST"],
            ["LIFETIME_STANDARD_AFTER"],
        ],
    )
]

# The reporting fixture exercises every result path through the public runner.
# Its process status and output preserve the contract seen by repository tests.
HARNESS = check(
    name = "harness",
    srcs = ["harness.py"],
    args = [
        ".bin/bin/$(rootpath //:tests)",
        ".bin/bin/$(rootpath //validation/data:reporting)",
        ".bin/bin/$(rootpath //:benchmarks)",
        ".bin/bin/$(rootpath //validation/data:skipped)",
        ".bin/bin/$(rootpath //validation/data:empty)",
    ],
    data = [
        "//:benchmarks",
        "//:tests",
        "//validation/data:empty",
        "//validation/data:reporting",
        "//validation/data:skipped",
    ],
)

FORMAT = check(
    name = "format_native",
    srcs = ["format_native.py"],
    args = [".bin/bin/$(rootpath //:format_native)"],
    data = [
        "//:format_native",
        "//source/bazel:rules/.clang-format",
    ],
    tags = ["manual"],
    target_compatible_with = [NATIVE_OS],
)

check(
    name = "format_frontend",
    srcs = ["format_frontend.py"],
    args = [
        ".bin/bin/$(rootpath //:format_native)",
        ".bin/bin/$(rootpath //:_formatter_distribution)",
        NODE,
    ],
    data = [
        "format_editor.js",
        "//:_formatter_distribution",
        "//:format_native",
        "//:setup",
        "//source/vscode:sources",
    ],
    tags = ["manual"],
    target_compatible_with = [NATIVE_OS],
)

check(
    name = "format_native_configuration",
    srcs = ["format_native_configuration.py"],
    args = [".bin/bin/$(rootpath //:format_native)"],
    data = [
        "//:format_native",
        "//source/bazel:rules/.clang-format",
    ],
    tags = ["manual"],
    target_compatible_with = [NATIVE_OS],
)

check(
    name = "format_native_cli",
    srcs = ["format_native_cli.py"],
    args = [".bin/bin/$(rootpath //:format_native)"],
    data = [
        "//:format_native",
        "//source/bazel:rules/.clang-format",
    ],
    tags = ["manual"],
    target_compatible_with = [NATIVE_OS],
)

check(
    name = "format_native_guards",
    srcs = ["format_native_guards.py"],
    args = [
        ".bin/bin/$(rootpath //:format_native)",
        ".bin/bin/$(rootpath :ownership_native)",
    ],
    data = [
        ":ownership_native",
        "//:_format_commands",
        "//:format_native",
        "//source/bazel:rules/.clang-format",
    ],
    tags = ["manual"],
    target_compatible_with = [NATIVE_OS],
)

SOURCE_POLICY = check(
    name = "format_native_policy",
    srcs = ["format_native_policy.py"],
    args = [".bin/bin/$(rootpath //:format_native)"],
    data = [
        "//:format_native",
        "//source/bazel:rules/.clang-format",
        "//validation/data:format_native/data.h.txt",
    ],
    tags = ["manual"],
    target_compatible_with = [NATIVE_OS],
)

COMMENT_QUALITY = check(
    name = "format_native_comments",
    srcs = ["format_native_comments.py"],
    args = [
        ".bin/bin/$(rootpath //:format_native)",
        ".bin/bin/$(rootpath :comment_quality_native)",
        ".bin/bin/$(rootpath :comment_patterns_native)",
    ],
    data = [
        ":comment_patterns_native",
        ":comment_quality_native",
        "//:format_native",
        "//validation/data:comment_quality/corpus.jsonl",
        "//validation/data:comment_quality/native.jsonl",
    ],
    tags = ["manual"],
    target_compatible_with = [NATIVE_OS],
)

compilation_database(
    name = "format_commands_fixture",
    testonly = True,
    targets = ["//validation/data:compilation_fixture"],
)

check(
    name = "format_native_structure",
    srcs = ["format_native_structure.py"],
    args = [
        ".bin/bin/$(rootpath //:format_native)",
        ".bin/bin/$(rootpath :format_commands_fixture)",
        RESOURCE_INCLUDE,
    ],
    data = [
        ":format_commands_fixture",
        "//:format_native",
    ],
    tags = ["manual"],
    target_compatible_with = [NATIVE_OS],
)

# These native leaves prove the component graph and both library linkages in the
# current checkout before archive construction adds another repository boundary.
component_headers(
    name = "component_headers",
    component = "//validation/data:consumer",
    excluded = ["//validation/data:components/unrelated/value.h"],
    required = [
        "//validation/data:components/consumer/value.h",
        "//validation/data:components/foundation/value.h",
        "//validation/data:sdk/public.h",
    ],
)

cc_binary(
    name = "components",
    testonly = True,
    srcs = ["components.c"],
    linkstatic = False,
    deps = [":component_headers"],
)

cc_binary(
    name = "static",
    testonly = True,
    srcs = ["library.c"],
    linkstatic = False,
    deps = [
        "//validation/data:static",
        "//validation/data:system_host",
    ],
)

cc_binary(
    name = "shared",
    testonly = True,
    srcs = ["library.c"],
    linkstatic = False,
    deps = [
        "//validation/data:shared",
        "//validation/data:system_host",
    ],
)

cc_binary(
    name = "symbols",
    testonly = True,
    srcs = [
        "library.c",
        "symbols.c",
    ],
    linkstatic = False,
    deps = [
        "//validation/data:shared",
        "//validation/data:system_host",
    ],
)

SNAPSHOT = check(
    name = "snapshot",
    srcs = ["snapshot.py"],
)

# The primary fixture publishes the component surface and the runtime graph
# consumed by the temporary external workspace.
package_release(
    name = "fixture",
    testonly = True,
    component_dependencies = {
        "api": ["system_abi"],
        "system_abi": [],
    },
    components = {
        "//validation/data:api": "api",
        "//validation/data:public": "system_abi",
    },
    project = "toolchain_test",
    shared = "//validation/data:shared",
    static = "//validation/data:static",
    tags = ["manual"],
)

# A separate release gives the consumer an explicit SDK dependency. Matching
# runtime payloads then converge through archive metadata during import.
package_release(
    name = "dependency",
    testonly = True,
    component_dependencies = {"api": []},
    components = {"//validation/data:dependency_api": "api"},
    project = "tetro_toolchain",
    shared = "//validation/data:dependency_shared",
    static = "//validation/data:dependency_static",
    tags = ["manual"],
)

# The checksum output group is the release inventory consumed by sdk.py.
# Like its release input, it stays out of local wildcard builds.
filegroup(
    name = "checksum",
    testonly = True,
    srcs = [":fixture"],
    output_group = "checksum",
    tags = ["manual"],
)

# This test creates a fresh Bazel workspace and consumes the candidate source
# and binary archives through their public module extension. The complete
# platform matrix is explicit, including through the integration suite.
SDK = [
    check(
        name = "sdk" if case == "all" else "sdk_" + case,
        srcs = ["sdk.py"],
        args = [
            ".bin/bin/$(rootpath //:_candidate_snapshot)",
            ".bin/bin/$(rootpath :checksum)",
            ".bin/bin/$(rootpath //validation/integration/linkage:checksum)",
            ".bin/bin/$(rootpath //validation/data:system_host_binary)",
            ".bin/bin/$(rootpath //:_formatter_distribution)",
            OBJDUMP,
            case,
        ],
        data = [
            ":checksum",
            ":dependency",
            ":fixture",
            "//:_candidate_snapshot",
            "//:_formatter_distribution",
            "//validation/data:system_host_binary",
            "//validation/integration/linkage:checksum",
            "//validation/integration/linkage:fixture",
        ],
        main = "sdk.py",
        tags = ["manual"],
    )
    for case in [
        "all",
        "matching",
        "mixed",
    ]
]

# Independent output roots force fresh release and SDK actions. Debug builds
# retain their source records without imposing byte equality on those records.
REPRODUCIBILITY = check(
    name = "reproducibility",
    srcs = ["reproducibility.py"],
    args = [".bin/bin/$(rootpath //:_candidate_snapshot)"],
    data = ["//:_candidate_snapshot"],
    tags = ["manual"],
)

# Web runners build the standalone platform explicitly, even on a native host.
WEB = check(
    name = "web",
    srcs = ["web.py"],
    args = [
        ".bin/bin/$(rootpath //:tests_web)",
        ".bin/bin/$(rootpath //:benchmarks_web)",
        "$(execpath @emscripten_node//:node)",
    ],
    data = [
        "//:benchmarks_web",
        "//:tests_web",
        "@emscripten_node//:node",
    ],
    tags = ["manual"],
)

# This target is the complete process, linkage and packaging boundary for a
# Toolchain checkout. Its leaves stay individually runnable during diagnosis.
runner(
    name = "integration",
    binaries = [
        ":components",
        ":shared",
        ":static",
        ":symbols",
    ] + [":" + name for name in LIFETIME],
    checks = [
        FORMAT,
        COMMENT_QUALITY,
        SOURCE_POLICY,
        COMPILE_ALLOCATION,
        LLVM,
        INSTALLATION,
        HARNESS,
        PROJECT,
        PACKAGES,
        REPRODUCIBILITY,
        SNAPSHOT,
        WEB,
        SDK[0],
    ],
    data = [":validation_data"],
)
