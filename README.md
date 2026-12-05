# Toolchain

Toolchain provides an opinionated all in one development toolchain for creating
cross platform SDKs using C/C++. Its goal is to automate every repeatable quality decision
across separate projects with different technical requirements while providing
portable infrastructure. The core infrastructure is built using Bazel.

Tetrodotoxin's requirements define Toolchain's primary direction. Independent
C and C++ projects can use the same public Bazel interface, project structure
and release guarantees.

## Using Toolchain

Each project checks in a `TETRO.project` containing its name,
release version and dependencies. Dependency versions are strings:

```json
{
  "name": "example",
  "version": "1.0.0",
  "dependencies": {
    "github.com": {
      "tetrodotoxin-dev": {"perimortem": "0.6.0"}
    }
  }
}
```

Copy the generated `MODULE.bazel` from the Toolchain release into the project
root. That file contains the shared bootstrap and changes only when upgrading
Toolchain. Toolchain automatically discovers and resolves any transitive
dependencies and verifies downloaded SDKs automatically.
Dependency descriptors contain versions without hand-maintained archive hashes.
The current package resolver only supports GitHub releases.

The root `BUILD` describes components and their build dependencies through
[`defs.bzl`](defs.bzl). Project-specific Bazel declarations stay in that file.

Toolchain supplies Linux, Windows and Web compiler environments and builds static
or shared component SDKs from the same project model. Toolchain includes it's own
in box testing and benchmark system, but you are more than welcome to configure your
own. If you are using Google Test and Google Benchmark they already have prepackaged
bazel repositories and are fairly easy to integrate:

 * [Google Test](https://registry.bazel.build/modules/googletest/)
 * [Google Benchmark](https://registry.bazel.build/modules/google_benchmark)

## Components and SDKs

Toolchain exposes canonical Bazel rules for compiling libraries and packaging
SDKs. Components drive those rules so source builds and binary SDKs expose the
same public module graph.

Components divide a library's public headers into modules with explicit
dependencies. Declare them in the root `BUILD`. This example creates a `core`
component and a `render` component that depends on it:

```starlark
load("@tetro_toolchain//:defs.bzl", "component", "project")

component(name = "core")
component(name = "render", deps = [":core"])
project(components = [":core", ":render"])
```

The `project()` declaration combines the components into static and shared
libraries, exposes their SDK interfaces and provides the standard validation,
formatting, release and setup commands. The lower-level `library()` and
`package()` declarations remain available for specialized library graphs.

All code that is part of a component, including private implementation details,
is stored under `source/<project>/<component>/`. Component sources and headers
are discovered from that directory; file-list overrides are not supported.

The SDK records component boundaries and external dependencies alongside each
platform library. The [package resolver](source/bazel/packages.bzl) exposes
shared components as `@packages//<project>:<component>` and static components as
`@packages//<project>/static:<component>`. For example, a consumer can depend on
`@packages//perimortem:core` or `@packages//perimortem/static:core` in its `BUILD`.
Published component dependencies are restored from SDK metadata.

The [explicit SDK extension](source/bazel/sdk.bzl) remains available for
consumers that supply their own archive pins and repository mappings.

## Testing

Similar to source code validation code is stored under `validation/<type>/`.
Validation supports both `tests` and `benchmarks` for as validation types.

To enable validation simply add the `validation()` macro to the root `BUILD` file. 
That adds the `:tests` and `:benchmarks` targets automatically.
Both programs can use any test artifacts under `validation/data`.

## Development

Repositories using Toolchain share these core bazel commands. With the
exception of the standard `build` command, all other commands use `bazel run :<command>`:

```sh
# Perform a complete host local build (default is --config=debug)
bazel build ...
bazel build ... --config=release

# Format and validate code standards for the entire repository
bazel run :format

# Runs all tests for the repository for all modules
bazel run :tests

# Runs all benchmarks for the repository (make sure to use release when not debugging)
bazel run :benchmarks --config=release

# Most hosts can also run tests for other configurations with the most common being Web.
bazel run :tests_web
bazel run :benchmarks_web
```

To keep the enviornment simple all tests are built as stand alone binary executables and
`bazel test ...` isn't supported by toolchain projects. This avoids several dependencies
such as Bash on Windows. To execute tests from the commandline use `bazel run :tests`
instead.

### Setup and installed tools

Run `bazel run :setup` before building a project for the first time. Setup
installs the pinned compiler and host SDK in a shared directory for your user
account, then sets up the project's Bazel and VS Code configuration. Every
repository uses the same installed tools. Running setup again reuses completed
installations and leaves unchanged configuration files alone.

To prepare all supported targets, run `bazel run :setup -- --all`. You can
also select additional targets with `--target linux`, `--target windows` or
`--target web`.

Tools are installed under `%LOCALAPPDATA%\Tetrodotoxin\Toolchain` on Windows
and `$XDG_DATA_HOME/tetrodotoxin/toolchain` on Linux, using
`~/.local/share/tetrodotoxin/toolchain` when `XDG_DATA_HOME` is unset. Set
`TETRO_TOOLCHAIN_ROOT` to choose another shared directory. Cleaning a
workspace leaves these installations intact.

The compiler reads installed SDK headers directly as system headers. Bazel
tracks the installation identity instead of scanning those folders, while
continuing to track your project's sources and dependency headers normally.
Upgrading a compiler or SDK selects a separate installation. For compiler or
SDK development, use `BAZEL_LLVM` or `TETRO_WINDOWS_SDK`; files selected through
these overrides remain tracked.

Use `bazel build ... --profile=build.json.gz` to investigate build latency.

## Release gates

Along with standard tests, Toolchain provides a `:format` command canonicalizes the code
and does it's best to cover code styling and standardization that clang-format can't catch.
It attempts to apply as many fixes as possible automatically and should be run frequently. 
Harder to catch cases like common problematic comment patterns use a classifier.

**Code must clear all `:format` checks including warnings before merging into `main`.**

### Oneshot release packaging

The recursive build command `bazel build ...` can be used to build all artifacts for the current host's target platform.
This makes it easy to run local tests and iterate without the overhead of release packaging.

For a full release Toolchain provides `bazel run :sdk`:

```sh
bazel run :sdk
```


The command formats sources, runs optimized host tests, builds all configured
SDK archives and creates the source snapshot last. Each failure stops the
release. Release settings are selected automatically.

Release outputs are collected under `.bin/release`, including `TETRO.project`,
the SDK archives and their generated checksums. Publish the descriptor and
checksum file alongside the archives so dependent projects can resolve them
by version.

The final snapshot requires a clean Git worktree. Review and commit any
formatting changes before rerunning the command.

> [!WARNING]
> Cross platform builds are supported, but executing Windows tests still requires
> a dedicated Windows host environment.

The snapshot contains the complete committed repository and should be provided
with the SDK for any published builds. Binaries built from the Source should generate
the exact hashes provided by the SDK.

Every project additionally creates a source snapshot from a clean Git commit that was used to
generate the SDK.

### Toolchain releases

Toolchain only ships a snapshot since Bazel consumes its Starlark and compiler declarations
as source. Toolchain provides extra integration tests for validating the toolchain itself by
preforming a mock SDK release.

The project and release-artifact name is `toolchain`, matching the GitHub
repository. Bazel's module identifier remains `tetro_toolchain`. A Toolchain
release includes `toolchain-<version>-source.tar.gz` and a generated consumer
`MODULE.bazel` with that archive's version and checksum already filled in.

It can be run with a single command as well. Toolchain still requires `:sdk`
for formatting and producing it's source snapshot:

```sh
bazel run :setup -- --all
bazel run //validation/integration:integration
bazel run :sdk
```

## Human workflows

Even if contributors are using agents all workflows across all Tetrodotoxin projects
must provide an accessable method for humans to develop directly. By default Tetrodotoxin
provides a VS Code workflow since it streamlines cross platform development.


For a full VS Code setup, run `bazel run :setup` to generate a
Toolchain compatible folder environment. It's optional but greatly
reduces editor integration setup.

Toolchain's implementation lives under [`source/bazel`](source/bazel), and
[`validation`](validation) exercises its public contract.

Toolchain uses the [MIT license](LICENSE).
