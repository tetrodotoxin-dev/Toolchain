# Copyright (c) 2023-present Matt Kaes and contributors

"""Build a source project from the component targets in its root BUILD file.

Components own their files and dependency edges. The project combines their
objects into one SDK runtime and publishes the same component interfaces.
Native validation uses the shared runtime so missing exports fail before
release; Web validation links the static runtime into its Node program.
"""

load("@rules_cc//cc:cc_binary.bzl", "cc_binary")
load("@rules_cc//cc:cc_import.bzl", "cc_import")
load("@rules_cc//cc:cc_library.bzl", "cc_library")
load("@rules_cc//cc:cc_static_library.bzl", "cc_static_library")
load("@rules_cc//cc/common:cc_common.bzl", "cc_common")
load("@rules_cc//cc/common:cc_info.bzl", "CcInfo")
load("@tetro_project//:project.bzl", "NAME")
load(":package.bzl", "package")
load(":rules/compilation.bzl", "compilation_database")
load(":rules/format.bzl", "format")
load(":rules/library.bzl", "WINDOWS", "shared_library", "static_library")
load(":rules/setup.bzl", "setup")
load(":rules/validation.bzl", "validation")

_HEADERS = ["h", "hpp"]
_SOURCES = ["c", "cpp"]

def _root():
    if native.package_name():
        fail("project declarations belong in the repository root BUILD file")

def _files(name, extensions, abi = False):
    root = "source/" + NAME + "/" + name + "/"
    abi_root = root + "abi/"
    return native.glob(
        [(abi_root if abi else root) + "**/*." + extension for extension in extensions],
        exclude = [] if abi else [abi_root + "**"],
        allow_empty = True,
    )

def _local_component(target):
    return (
        target.workspace_root == native.package_relative_label(":_").workspace_root and
        not target.package
    )

def _shared(label):
    target = native.package_relative_label(label)
    if _local_component(target):
        return ":_" + target.name + "_shared"

    return label

def _abi_dependencies(deps):
    result = []
    packages = str(native.package_relative_label("@packages//:_")).split("//", 1)[0]
    for dep in deps:
        target = native.package_relative_label(dep)
        if _local_component(target) and _files(target.name, ["h"], abi = True):
            result.append(":" + target.name + "_abi")
        elif str(target).split("//", 1)[0] == packages:
            result.append(target.same_package_label("_sdk_abi_" + target.name))

    return result

def component(
        name,
        deps = [],
        defines = [],
        local_defines = [],
        implementation_deps = [],
        **kwargs):
    """Compile one component from source/<module>/<name> and its declared deps.

    The public target is a static C++ library. A private compilation uses the
    project's export annotation for its shared runtime. Local dependencies name
    other components; external SDK labels keep their own linkage and defines.
    An abi directory with C headers publishes a sibling ABI target. Its adapter
    compiles against the native component and inherits ABI interfaces from the
    same public component dependencies.
    """
    _root()
    if name.endswith("_abi"):
        fail("Component names ending in _abi are reserved for generated ABI targets: " + name)

    for dependencies in [deps, implementation_deps]:
        if type(dependencies) == "list":
            for dep in dependencies:
                if native.package_relative_label(dep).name.endswith("_abi"):
                    fail("Native component " + name + " cannot depend directly on an ABI target: " + str(dep))

    sources = _files(name, _SOURCES)
    headers = _files(name, _HEADERS)
    abi_headers = _files(name, ["h"], abi = True)
    abi_sources = _files(name, _SOURCES, abi = True)
    abi_private_headers = _files(name, ["hpp"], abi = True)
    if abi_headers:
        fused_headers = [header for header in headers if header.endswith(".h")]
        if fused_headers:
            fail("Move C headers into the ABI directory for " + name + ": " + ", ".join(fused_headers))

    if not abi_headers and (abi_sources or abi_private_headers):
        fail("Component " + name + " has ABI implementation files without an ABI header")

    export = NAME.upper().replace("-", "_").replace(".", "_") + "_EXPORT=1"
    common = dict(kwargs)
    common.setdefault("visibility", ["//visibility:public"])
    # A broad include root from any sibling would expose the project's ABI headers.
    if native.glob(["source/" + NAME + "/*/abi/**/*.h"], allow_empty = True):
        common["strip_include_prefix"] = "/source"
    else:
        common["includes"] = ["source"]
    static_library(
        name = name,
        srcs = sources,
        hdrs = headers,
        textual_hdrs = [],
        deps = deps,
        implementation_deps = implementation_deps,
        defines = defines,
        local_defines = local_defines,
        **common
    )

    shared = dict(common)
    shared["visibility"] = ["//visibility:private"]
    shared["linkstatic"] = True
    shared["alwayslink"] = True
    cc_library(
        name = "_" + name + "_shared",
        srcs = sources,
        hdrs = headers,
        textual_hdrs = [],
        deps = [_shared(dep) for dep in deps] + [Label("//source:headers")],
        implementation_deps = [_shared(dep) for dep in implementation_deps],
        defines = defines,
        local_defines = local_defines + [export],
        **shared
    )

    if not abi_headers:
        return

    if type(deps) != "list":
        fail("ABI component " + name + " requires a platform-independent public dependency list")

    abi_deps = _abi_dependencies(deps)
    static_library(
        name = name + "_abi",
        srcs = abi_sources + abi_private_headers,
        hdrs = abi_headers,
        deps = abi_deps,
        implementation_deps = [":" + name] + implementation_deps,
        defines = defines,
        local_defines = local_defines,
        **common
    )
    cc_library(
        name = "_" + name + "_abi_shared",
        srcs = abi_sources + abi_private_headers,
        hdrs = abi_headers,
        deps = [_shared(dep) for dep in abi_deps] + [Label("//source:headers")],
        implementation_deps = [":_" + name + "_shared"] + [_shared(dep) for dep in implementation_deps],
        defines = defines,
        local_defines = local_defines + [export],
        **shared
    )

def binary(name, deps = [], **kwargs):
    """Declare a native executable from source/<module>/<name>."""
    _root()
    cc_binary(
        name = name,
        srcs = _files(name, _SOURCES + _HEADERS),
        deps = deps + [Label("//source:headers")],
        **kwargs
    )

def _component_interface_impl(ctx):
    """Keep headers and link requirements left outside the project runtime.

    The project library absorbs component objects. Prebuilt SDK libraries and
    authored linker flags remain requirements of its consumers, alongside the
    component headers and definitions.
    """
    merged = cc_common.merge_cc_infos(cc_infos = [dep[CcInfo] for dep in ctx.attr.deps])
    inputs = []
    for entry in merged.linking_context.linker_inputs.to_list():
        libraries = [
            library
            for library in entry.libraries
            if not library.objects and not library.pic_objects
        ]

        inputs.append(
            cc_common.create_linker_input(
                owner = entry.owner,
                libraries = depset(libraries),
                user_link_flags = entry.user_link_flags,
                additional_inputs = depset(entry.additional_inputs),
            ),
        )

    return [
        CcInfo(
            compilation_context = merged.compilation_context,
            linking_context = cc_common.create_linking_context(
                linker_inputs = depset(inputs),
            ),
        ),
        DefaultInfo(
            runfiles = ctx.runfiles().merge_all(
                [dep[DefaultInfo].default_runfiles for dep in ctx.attr.deps],
            ),
        ),
    ]

_component_interface = rule(
    implementation = _component_interface_impl,
    attrs = {"deps": attr.label_list(providers = [CcInfo])},
)

def project(name = None, components = []):
    """Publish the component graph as static/shared SDKs and runnable validation.

    Name defaults to the TETRO.project identity and must match it. Components
    supply the source graph once; SDK metadata follows their actual dependency
    targets. The standard format, tests, benchmarks, Web runners, SDK release
    and setup commands are declared together from this root entry point.
    """
    _root()

    name = name or NAME
    if name != NAME:
        fail("project name must match TETRO.project")

    abi = [
        ":" + target.name + "_abi"
        for target in [native.package_relative_label(component) for component in components]
        if _local_component(target) and _files(target.name, ["h"], abi = True)
    ]
    components = components + abi

    cc_static_library(
        name = "_" + name + "_archive",
        deps = components,
        # LLVM's Windows librarian does not implement MSVC's symbol-check flag.
        features = select({WINDOWS: ["-symbol_check"], "//conditions:default": []}),
        visibility = ["//visibility:private"],
    )

    _component_interface(
        name = "_" + name + "_interface",
        deps = components,
        visibility = ["//visibility:private"],
    )

    cc_import(
        name = name,
        static_library = ":_" + name + "_archive",
        deps = [":_" + name + "_interface"],
        visibility = ["//visibility:public"],
    )

    _component_interface(
        name = "_" + name + "_shared_interface",
        deps = [_shared(component) for component in components],
        visibility = ["//visibility:private"],
    )

    shared_library(
        name = name + "_shared",
        deps = [_shared(component) for component in components],
        exports_filter = [_shared(component) for component in components],
        header_deps = [":_" + name + "_shared_interface"],
        shared_lib_name = select(
            {WINDOWS: name + ".dll", "//conditions:default": "lib" + name + ".so"},
        ),
        visibility = ["//visibility:public"],
    )

    package(
        module = name,
        components = components,
        static = ":" + name,
        shared = ":" + name + "_shared",
    )

    compilation_database(
        name = "_format_commands",
        targets = components + [":tests", ":benchmarks"],
        testonly = True,
        tags = ["manual"],
    )
    format()
    validation(deps = [":" + name + "_shared"], web_deps = [":" + name])
    setup()
