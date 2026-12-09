# Copyright (c) 2023-present Matt Kaes and contributors

"""Install shared tools and the project's Bazel and VS Code configuration."""

load("@host_tools//:settings.bzl", "HOST_SYSTEM")
load(":rules/python.bzl", "python_launcher")

def _install(ctx):
    """Prepare the shared configuration and its host installer.

    Args:
        ctx: Rule context containing the shared Bazel and editor files.

    Returns:
        DefaultInfo for the installer and its adjacent configuration files.
    """
    directory = ctx.label.name + ".files"
    outputs = []
    for source in ctx.files._configuration + ctx.files._installation + [ctx.file._bazelrc, ctx.file._metadata]:
        output = ctx.actions.declare_file(directory + "/" + source.basename)
        ctx.actions.symlink(output = output, target_file = source)
        outputs.append(output)

    # Toolchain's source headers enter compilation through source include paths.
    # Setup exposes an output view for the editor before a C++ build has run.
    # The file group keeps setup independent of C++ toolchain resolution.
    for header in ctx.files._headers:
        path = header.short_path.split("source/", 1)[1]
        output = ctx.actions.declare_file(directory + "/include/" + path)
        ctx.actions.symlink(output = output, target_file = header)
        outputs.append(output)

    driver = ctx.actions.declare_file(ctx.label.name + ".py")
    ctx.actions.symlink(output = driver, target_file = ctx.file._driver)
    executable = python_launcher(ctx, driver)
    outputs.extend([driver, executable])

    runfiles = ctx.runfiles(files = outputs)
    return [
        DefaultInfo(executable = executable, files = depset(outputs), runfiles = runfiles),
    ]

_setup = rule(
    implementation = _install,
    executable = True,
    attrs = {
        "_launcher": attr.label(
            default = Label(
                "//source/bazel:rules/python.cmd.tpl" if HOST_SYSTEM == "windows" else "//source/bazel:rules/python.sh.tpl",
            ),
            allow_single_file = True,
        ),
        "_driver": attr.label(default = Label("//source/bazel:rules/setup.py"), allow_single_file = True),
        "_metadata": attr.label(default = Label("@host_tools//:installation.json"), allow_single_file = True),
        "_installation": attr.label_list(default = [
            Label("//source:sdk/" + name)
            for name in ["installation.py", "acquire.py", "normalize.py", "llvm.py", "llvm_development.py", "pcre2.py", "tools.json", "linux.json", "windows.json"]
        ], allow_files = True),
        "_bazelrc": attr.label(default = Label("//:.bazelrc"), allow_single_file = True),
        "_headers": attr.label(default = Label("//source:header_files")),
        "_configuration": attr.label_list(
            default = [
                Label("//source/vscode:c_cpp_properties.json"),
                Label("//source/vscode:settings.json"),
                Label("//source/vscode:launch.json"),
                Label("//source/vscode:tasks.json"),
                Label("//source/vscode:extensions.json"),
            ],
            allow_files = True,
        ),
    },
)

def setup(name = "setup"):
    """Prepare the shared compiler, target SDKs and project editor settings.

    Setup installs the host environment by default. --target adds Linux,
    Windows or Web, and --all installs every supported target. Installations
    are shared across repositories and remain in place after workspace cleanup.
    Vendor pins and the extraction recipe identify each immutable installation;
    completed installations are reused without scanning their contents.
    --editor explicitly installs the bundled VS Code formatter and enables
    format on save. Ordinary setup leaves extension installation to the user.

    TETRO_TOOLCHAIN_ROOT selects the shared directory. BAZEL_LLVM and
    TETRO_WINDOWS_SDK select mutable development installations instead.
    Setup replaces changed .bazelrc and .vscode files, preserves identical
    files and leaves .bazelrc.local alone. Editor settings reference the
    installed compiler and SDK headers as well as project dependency views.

    Args:
        name: Installer target name, defaulting to setup at the project root.
    """
    if native.package_name():
        fail("setup must be declared from the repository root BUILD file")

    _setup(name = name)
    if name != "vscode":
        native.alias(
            name = "vscode",
            actual = ":" + name,
            deprecation = "Use :setup to install the Bazel and VS Code configuration.",
            tags = ["manual"],
        )
