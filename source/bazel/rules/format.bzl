# Copyright (c) 2023-present Matt Kaes and contributors

"""Run the native formatter with the project's compiler configuration."""

load("@formatter_tools//:settings.bzl", "FORMAT_NATIVE")
load("@host_tools//:settings.bzl", "HOST_SYSTEM")

def _format_impl(ctx):
    formatter = FORMAT_NATIVE
    files = list(ctx.files.commands)
    if ctx.attr.binary:
        binary = ctx.actions.declare_file(ctx.label.name + ".backend" + (".exe" if HOST_SYSTEM == "windows" else ""))
        ctx.actions.symlink(output = binary, target_file = ctx.executable.binary, is_executable = True)
        files.append(binary)
        formatter = '"%~dp0' + binary.basename + '"' if HOST_SYSTEM == "windows" else '"$directory/' + binary.basename + '"'
    else:
        files.extend(ctx.files.installation)
        if not formatter:
            fail("The native formatter is not packaged for this host yet.")
        if HOST_SYSTEM == "windows":
            formatter = '"' + formatter.replace("%", "%%") + '"'
        else:
            formatter = "'" + formatter.replace("'", "'\\''") + "'"

    configuration = ctx.actions.declare_file(ctx.label.name + ".clang-format")
    executable = ctx.actions.declare_file(ctx.label.name + (".cmd" if HOST_SYSTEM == "windows" else ".sh"))
    ctx.actions.symlink(output = configuration, target_file = ctx.file._configuration)
    ctx.actions.expand_template(
        template = ctx.file._launcher,
        output = executable,
        substitutions = {
            "__FORMATTER__": formatter,
            "__STYLE__": configuration.basename,
            # The output prefix can differ during bootstrap or a user's build.
            # The launcher knows its database without rediscovering that prefix.
            "__COMMANDS__": ctx.file.commands.short_path.rsplit("/", 1)[0],
        },
        is_executable = True,
    )
    files.extend([executable, configuration])
    return [DefaultInfo(executable = executable, files = depset([executable]), runfiles = ctx.runfiles(files = files))]

_format = rule(
    implementation = _format_impl,
    executable = True,
    attrs = {
        "binary": attr.label(executable = True, cfg = "exec"),
        "commands": attr.label(mandatory = True, allow_single_file = True),
        "installation": attr.label(),
        "_configuration": attr.label(default = Label("//source/bazel:rules/.clang-format"), allow_single_file = True),
        "_launcher": attr.label(default = Label("//source/bazel:rules/format.cmd.tpl" if HOST_SYSTEM == "windows" else "//source/bazel:rules/format.sh.tpl"), allow_single_file = True),
    },
)

def format():
    """Declare :format using the shared native tool and actual compiler flags.

    File and directory arguments select a mutable subset; no arguments or --all
    select the standard source directories. Recursive scans skip validation/data;
    select a fixture file or directory explicitly to format it.
    --dry-run preserves source files.
    --check still applies edits but prints only violation, comment and time totals.
    Toolchain development builds its own executable. Other repositories use the
    checksum-verified executable installed once by :setup.
    """
    if native.package_name():
        fail("format must be declared from the repository root BUILD file")

    _format(
        name = "format",
        binary = Label("//source/toolchain/format_native:format_native") if native.module_name() == "tetro_toolchain" else None,
        installation = None if native.module_name() == "tetro_toolchain" else Label("@formatter_tools//:files"),
        commands = ":_format_commands",
        testonly = True,
    )
