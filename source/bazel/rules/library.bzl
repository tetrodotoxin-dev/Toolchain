# Copyright (c) 2023-present Matt Kaes and contributors

"""Compile static libraries and explicitly exported shared libraries."""

load("@rules_cc//cc:cc_import.bzl", "cc_import")
load("@rules_cc//cc:cc_library.bzl", "cc_library")
load("@rules_cc//cc:cc_shared_library.bzl", "cc_shared_library")
load("@rules_cc//cc/common:cc_common.bzl", "cc_common")
load("@rules_cc//cc/common:cc_info.bzl", "CcInfo")
load("@rules_cc//cc/common:cc_shared_library_info.bzl", "CcSharedLibraryInfo")
load("@tetro_project//:project.bzl", "NAME")
load(":toolchains/platforms.bzl", "PLATFORMS")

LINUX = PLATFORMS["linux-x86_64-v3"].condition
WEB = PLATFORMS["wasm32-emscripten"].condition
WINDOWS = PLATFORMS["windows-x86_64-msvc"].condition

def library(
        name = None,
        module = None,
        linkage = "static",
        components = {},
        component_deps = {},
        srcs = [],
        hdrs = [],
        includes = [],
        deps = [],
        defines = [],
        **kwargs):
    """Compile a library and declare its component header interfaces.

    Components follow the source/<module>/<component> layout. Their dependency
    mapping describes public header requirements. The common runtime contains
    the implementations, including dependencies private to those implementations.
    Declare these neutral header interfaces once when compiling both variants.

    Args:
        name: Compiled target name, defaulting to module.
        module: Library identity and header directory, defaulting to the
            TETRO.project name. Its uppercase spelling identifies EXPORTED(MODULE).
        linkage: Either static or shared, defaulting to static.
        components: Component names mapped to their sibling component dependencies.
        component_deps: Component names mapped to external public dependencies.
        srcs: Implementation sources.
        hdrs: Public headers for the complete library.
        includes: Public include directories relative to this Bazel package.
        deps: External dependencies required by the public headers.
        defines: Definitions shared by the library and component consumers.
        **kwargs: Additional attributes for the selected library variant.
    """
    module = module or NAME
    if linkage not in ["static", "shared"]:
        fail("library linkage must be static or shared")

    unknown = [component for component in component_deps if component not in components]
    if unknown:
        fail("component_deps names undeclared components: " + str(unknown))

    for component, dependencies in components.items():
        unknown = [
            dependency
            for dependency in dependencies
            if dependency not in components
        ]

        if unknown:
            fail(
                "component " +
                component +
                " names undeclared sibling components: " +
                str(unknown),
            )

    common = {
        key: kwargs[key]
        for key in [
            "visibility",
            "testonly",
            "target_compatible_with",
            "compatible_with",
        ]
        if key in kwargs
    }

    for component, dependencies in components.items():
        cc_library(
            name = component,
            hdrs = native.glob(
                [
                    module + "/" + component + "/**/*.h",
                    module + "/" + component + "/**/*.hpp",
                ],
                allow_empty = True,
            ),
            includes = includes,
            defines = defines,
            deps = [":" + dependency for dependency in dependencies] +
                   component_deps.get(component, []) +
                   [Label("//source:headers")],
            **common
        )

    compile_library = static_library if linkage == "static" else shared_library
    compile_library(
        name = name or module,
        project = module,
        srcs = srcs,
        hdrs = hdrs,
        includes = includes,
        deps = deps,
        defines = defines,
        **kwargs
    )

def _project_name(project):
    """Turn a declared project name into its EXPORTED identifier.

    Args:
        project: Explicit project name, or None for the TETRO.project identity.

    Returns:
        An uppercase identifier with dots and hyphens replaced by underscores.
    """
    value = (
        (project or NAME).upper().replace("-", "_").replace(".", "_")
    )

    if (
        not value or
        value[0] in "0123456789" or
        any(
            [
                letter not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ_0123456789"
                for letter in value.elems()
            ],
        )
    ):
        fail("project must identify the library used by EXPORTED(PROJECT)")

    return value

def static_library(
        name,
        deps = [],
        project = None,
        defines = [],
        implementation_deps = [],
        **kwargs):
    """Compile a static library with Toolchain's export annotation available.

    PROJECT_STATIC=1 reaches this implementation and its consumers so both
    use ordinary declarations for EXPORTED(PROJECT).

    Args:
        name: Static library target name.
        deps: C++ dependencies required by the public interface.
        implementation_deps: Dependencies whose headers and definitions are
            available only to this library's sources. Link requirements reach
            consumers because a static archive leaves its references unresolved.
        project: EXPORTED identifier, defaulting to the uppercase TETRO.project name.
        defines: Additional definitions shared with consumers.
        **kwargs: Additional cc_library attributes.
    """
    cc_library(
        name = name,
        deps = deps + [Label("//source:headers")],
        implementation_deps = implementation_deps,
        defines = defines + [_project_name(project) + "_STATIC=1"],
        linkstatic = True,
        **kwargs
    )

def _shared_runtime_impl(ctx):
    """Expose the shared link's remaining binary dependencies.

    Args:
        ctx: Rule context selecting the completed cc_shared_library.

    Returns:
        C++ linker inputs for the remaining shared dependencies.
    """
    shared = ctx.attr.shared[CcSharedLibraryInfo]
    primary = ctx.attr.shared[DefaultInfo].files.to_list()

    # The completed link identifies embedded static code and the shared
    # dependencies carried onward to consumers. Reusing that result keeps an
    # alwayslink implementation archive inside its completed shared object.
    libraries = [
        library
        for library in shared.linker_input.libraries
        if (library.resolved_symlink_dynamic_library or library.dynamic_library) not in
           primary
    ]

    inputs = [
        cc_common.create_linker_input(owner = ctx.label, libraries = depset(libraries)),
    ]

    inputs.extend(
        [dependency.linker_input for dependency in shared.dynamic_deps.to_list()],
    )

    return [
        CcInfo(
            linking_context = cc_common.create_linking_context(
                linker_inputs = depset(inputs),
            ),
        ),
    ]

_shared_runtime = rule(
    implementation = _shared_runtime_impl,
    attrs = {"shared": attr.label(mandatory = True, providers = [CcSharedLibraryInfo])},
)

def shared_library(
        name,
        srcs = [],
        hdrs = [],
        deps = [],
        project = None,
        copts = [],
        defines = [],
        local_defines = [],
        includes = [],
        linkopts = [],
        shared_lib_name = None,
        user_link_flags = [],
        features = [],
        tags = [],
        implementation_deps = [],
        header_deps = None,
        **kwargs):
    """Compile a shared library and expose its headers and binary to consumers.

    PROJECT_EXPORT=1 belongs to this target's source compilation. Consumers
    use the import form of each EXPORTED(PROJECT) declaration.
    Dependencies keep their own linkage and compilation settings.

    Args:
        name: Shared library target name and default binary stem.
        srcs: Implementation sources compiled with PROJECT_EXPORT=1.
        hdrs: Public headers available to this library and its consumers.
        deps: Libraries and headers required by the public interface.
        implementation_deps: Dependencies available to implementation sources.
            Their headers and definitions stay private. Static code is absorbed
            by this shared library and shared dependencies remain available to
            consumers and release packaging.
        header_deps: Optional public interface targets after implementation
            libraries have been absorbed into the shared object. Defaults to
            the complete declared header interface.
        project: EXPORTED identifier, defaulting to the uppercase TETRO.project name.
        copts: Additional options for implementation compilation.
        defines: Additional definitions shared with consumers.
        local_defines: Additional definitions private to implementation sources.
        includes: Public include directories, relative to this Bazel package.
        linkopts: Link requirements shared with consumers, such as system libraries.
        shared_lib_name: Optional binary filename, including its extension.
        user_link_flags: Linker arguments private to this shared library's link.
        features: Additional C++ toolchain features.
        tags: Additional Bazel target tags.
        **kwargs: Additional cc_shared_library attributes.
    """
    visibility = kwargs.pop("visibility", None)
    common = {
        key: kwargs.pop(key)
        for key in ["testonly", "target_compatible_with", "compatible_with"]
        if key in kwargs
    }

    kwargs.update(common)

    headers = name + "_headers"
    implementation = name + "_implementation"
    shared = name + "_shared"
    interface = name + "_interface"
    runtime = name + "_runtime"
    link_deps = deps + implementation_deps
    compile_sources = srcs or header_deps == None
    if compile_sources:
        cc_library(
            name = headers,
            hdrs = hdrs,
            deps = deps + [Label("//source:headers")],
            defines = defines,
            includes = includes,
            visibility = ["//visibility:private"],
            **common
        )

        cc_library(
            name = implementation,
            srcs = srcs,
            deps = [":" + headers],
            implementation_deps = implementation_deps,
            copts = copts,
            local_defines = local_defines + [_project_name(project) + "_EXPORT=1"],
            linkopts = linkopts,
            linkstatic = True,
            features = features,
            tags = tags,
            visibility = ["//visibility:private"],
            **common
        )

        link_deps = [":" + implementation]

    # A project supplies compiled components and their public interface. It
    # needs the completed shared link, with no additional compilation facade.

    # EXPORTED(project) defines the exact Windows export surface. This feature
    # selection keeps annotated symbols authoritative, while the tag selects
    # rules_cc's empty-DEF import-library path for cross builds. Linux resolves
    # every shared symbol and finds packaged runtimes beside the primary binary.
    cc_shared_library(
        name = shared,
        deps = link_deps,
        shared_lib_name = shared_lib_name or
                          select(
                              {WINDOWS: name + ".dll", "//conditions:default": "lib" + name + ".so"},
                          ),
        tags = tags + ["__DONT_DEPEND_ON_DEF_PARSER__"],
        features = features + ["-windows_export_all_symbols"],
        user_link_flags = select(
                              {LINUX: ["-Wl,-z,defs", "-Wl,-rpath,$ORIGIN"], "//conditions:default": []},
                          ) +
                          user_link_flags +
                          ([] if compile_sources else linkopts),
        visibility = ["//visibility:private"],
        **kwargs
    )

    native.filegroup(
        name = interface,
        srcs = [":" + shared],
        output_group = "interface_library",
        visibility = ["//visibility:private"],
        **common
    )

    _shared_runtime(
        name = runtime,
        shared = ":" + shared,
        visibility = ["//visibility:private"],
        **common
    )

    cc_import(
        name = name,
        shared_library = ":" + shared,
        interface_library = select(
            {WINDOWS: ":" + interface, "//conditions:default": None},
        ),
        deps = ([":" + headers] if header_deps == None else header_deps) +
               [":" + runtime],
        linkopts = linkopts,
        visibility = visibility,
        **common
    )
