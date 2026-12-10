# Copyright (c) 2023-present Matt Kaes and contributors

"""Build the AST rule's PCH with the selected C++ toolchain."""

load("@host_tools//:settings.bzl", "HOST_SYSTEM")
load("@rules_cc//cc:action_names.bzl", "CPP_COMPILE_ACTION_NAME")
load("@rules_cc//cc:find_cc_toolchain.bzl", "CC_TOOLCHAIN_ATTRS", "find_cpp_toolchain", "use_cc_toolchain")
load("@rules_cc//cc/common:cc_common.bzl", "cc_common")

def _pch(ctx):
    toolchain = find_cpp_toolchain(ctx)
    features = cc_common.configure_features(
        ctx = ctx,
        cc_toolchain = toolchain,
        requested_features = ctx.features,
        unsupported_features = ctx.disabled_features,
    )
    pch = ctx.actions.declare_file(ctx.label.name + ".pch")
    windows = HOST_SYSTEM == "windows"
    object_file = ctx.actions.declare_file(ctx.label.name + ".obj") if windows else pch
    variables = cc_common.create_compile_variables(
        feature_configuration = features,
        cc_toolchain = toolchain,
        source_file = ctx.file.source.path if windows else ctx.file.header.path,
        output_file = object_file.path,
        user_compile_flags = ctx.fragments.cpp.copts + ctx.fragments.cpp.cxxopts + ctx.attr.copts + (["/Isource"] if windows else ["-Isource", "-xc++-header"]),
    )
    command = cc_common.get_memory_inefficient_command_line(
        feature_configuration = features,
        action_name = CPP_COMPILE_ACTION_NAME,
        variables = variables,
    ) + (["/Yctoolchain/format_native/pch.hpp", "/Fp" + pch.path] if windows else [])
    environment = cc_common.get_environment_variables(
        feature_configuration = features,
        action_name = CPP_COMPILE_ACTION_NAME,
        variables = variables,
    )
    ctx.actions.run(
        executable = cc_common.get_tool_for_action(
            feature_configuration = features,
            action_name = CPP_COMPILE_ACTION_NAME,
        ),
        arguments = command,
        env = environment,
        inputs = depset(
            [ctx.file.source, ctx.file.header] + ctx.files._installation,
            transitive = [toolchain.all_files],
        ),
        outputs = [pch, object_file] if windows else [pch],
        mnemonic = "CppPch",
        progress_message = "Precompiling Clang interfaces for the native formatter",
    )
    return [DefaultInfo(files = depset([pch]))]

formatter_pch = rule(
    implementation = _pch,
    attrs = {
        "source": attr.label(allow_single_file = True, mandatory = True),
        "header": attr.label(allow_single_file = True, mandatory = True),
        "copts": attr.string_list(),
        "_installation": attr.label_list(default = [
            Label("@host_tools//:files"),
            Label("@windows_sdk//:files" if HOST_SYSTEM == "windows" else "@linux_sdk//:files"),
            Label("@llvm_development//:files"),
        ]),
    } | CC_TOOLCHAIN_ATTRS,
    toolchains = use_cc_toolchain(),
    fragments = ["cpp"],
)
