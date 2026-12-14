# Copyright (c) 2023-present Matt Kaes and contributors

"""Export configured C and C++ commands without building their objects."""

load("@host_tools//:settings.bzl", "PYTHON")
load("@rules_cc//cc:action_names.bzl", "CPP_COMPILE_ACTION_NAME", "C_COMPILE_ACTION_NAME")
load("@rules_cc//cc:find_cc_toolchain.bzl", "CC_TOOLCHAIN_ATTRS", "find_cpp_toolchain", "use_cc_toolchain")
load("@rules_cc//cc/common:cc_common.bzl", "cc_common")
load("@rules_cc//cc/common:cc_info.bzl", "CcInfo")

_CommandsInfo = provider(fields = ["commands", "headers"])

def _collect(target, ctx):
    transitive = []
    headers = []
    for attribute in ["deps", "implementation_deps"]:
        for dependency in getattr(ctx.rule.attr, attribute, []):
            if _CommandsInfo in dependency:
                transitive.append(dependency[_CommandsInfo].commands)
                headers.append(dependency[_CommandsInfo].headers)

    commands = []
    if CcInfo in target and not target.label.workspace_root:
        compilation = target[CcInfo].compilation_context
        headers.append(compilation.headers)
        sources = [
            source
            for source in getattr(ctx.rule.files, "srcs", [])
            if source.extension in ["c", "cpp", "h", "hpp"]
        ]
        owned_headers = {
            header: True
            for attribute in ["hdrs", "textual_hdrs"]
            for header in getattr(ctx.rule.files, attribute, [])
            if header.extension in ["h", "hpp"] and header.is_source and not header.owner.workspace_root
        }
        # The target supplies the header's configuration even when it has no translation unit.
        # Without an exact entry, Clang may select a same-named source from another component.
        if sources or owned_headers:
            private_deps = [
                dep[CcInfo]
                for dep in getattr(ctx.rule.attr, "implementation_deps", [])
                if CcInfo in dep
            ]
            public_compilation = compilation
            if private_deps:
                compilation = cc_common.merge_cc_infos(
                    cc_infos = [target[CcInfo]] + private_deps,
                ).compilation_context
                headers.append(compilation.headers)

            toolchain = find_cpp_toolchain(ctx)
            features = cc_common.configure_features(
                ctx = ctx,
                cc_toolchain = toolchain,
                requested_features = ctx.features,
                unsupported_features = ctx.disabled_features,
            )
            for source in sources + owned_headers.keys():
                # Public headers use the include scope available to consumers. Headers listed
                # in srcs retain the implementation scope of their neighboring sources.
                source_compilation = public_compilation if source in owned_headers else compilation
                c_source = source.extension in ["c", "h"]
                language_flags = ctx.fragments.cpp.conlyopts if c_source else ctx.fragments.cpp.cxxopts
                action = C_COMPILE_ACTION_NAME if c_source else CPP_COMPILE_ACTION_NAME
                flags = ctx.fragments.cpp.copts + language_flags + getattr(ctx.rule.attr, "copts", [])
                flags = [ctx.expand_location(flag, targets = getattr(ctx.rule.attr, "additional_compiler_inputs", [])) for flag in flags]
                variables = cc_common.create_compile_variables(
                    feature_configuration = features,
                    cc_toolchain = toolchain,
                    source_file = source.path,
                    output_file = source.path + ".format.o",
                    user_compile_flags = flags,
                    include_directories = source_compilation.includes,
                    quote_include_directories = source_compilation.quote_includes,
                    system_include_directories = source_compilation.system_includes,
                    preprocessor_defines = depset(
                        transitive = [source_compilation.defines, public_compilation.local_defines],
                    ),
                )
                arguments = [cc_common.get_tool_for_action(feature_configuration = features, action_name = action)]
                arguments += cc_common.get_memory_inefficient_command_line(
                    feature_configuration = features,
                    action_name = action,
                    variables = variables,
                )
                commands.append(json.encode({"file": source.path, "arguments": arguments}))

    return [_CommandsInfo(commands = depset(commands, transitive = transitive), headers = depset(transitive = headers))]

_commands = aspect(
    implementation = _collect,
    attr_aspects = ["deps", "implementation_deps"],
    attrs = CC_TOOLCHAIN_ATTRS,
    toolchains = use_cc_toolchain(),
    fragments = ["cpp"],
)

def _database(ctx):
    template = ctx.actions.declare_file(ctx.label.name + ".json")
    output = ctx.actions.declare_file(ctx.label.name + "/compile_commands.json")
    commands = depset(transitive = [target[_CommandsInfo].commands for target in ctx.attr.targets])
    headers = depset(transitive = [target[_CommandsInfo].headers for target in ctx.attr.targets])
    ctx.actions.write(template, "[" + ",".join(commands.to_list()) + "]\n")
    ctx.actions.run(
        executable = PYTHON,
        arguments = [ctx.file._writer.path, template.path, output.path],
        inputs = depset([ctx.file._writer, template], transitive = [headers]),
        outputs = [output],
        # The database names this machine's persistent execroot. A sandbox
        # directory disappears after export, and another cache root is stale.
        execution_requirements = {
            "no-sandbox": "1",
            "no-remote": "1",
            "no-cache": "1",
        },
        mnemonic = "CompilationDatabase",
        progress_message = "Exporting compiler configuration for the native formatter",
    )
    return [DefaultInfo(files = depset([output]))]

compilation_database = rule(
    implementation = _database,
    attrs = {
        "targets": attr.label_list(aspects = [_commands]),
        "_writer": attr.label(default = Label("//source/bazel:rules/compilation.py"), allow_single_file = True),
    },
)
