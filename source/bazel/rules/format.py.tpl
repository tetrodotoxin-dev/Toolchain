#!__PYTHON__
# Copyright (c) 2023-present Matt Kaes and contributors

"""Apply Toolchain's pinned C and C++ format and source policy."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

STARTED = time.perf_counter()
sys.path.insert(0, str(Path(__file__).resolve().parent))
from format_policy import (
    canonicalize_source,
    comment_errors,
    duplicate_implementation_type_errors,
    format_source,
    source_errors,
)

CLANG_FORMAT = __CLANG_FORMAT__
CONFIGURATION = Path(__file__).with_name("__CONFIGURATION__")
DIRECTORIES = ("source", "validation", "examples", "tests", "benchmarks")
EXTENSIONS = {".c", ".cpp", ".h", ".hpp"}
BUCKETS_BEGIN = "# SDK dependency include buckets begin."
BUCKETS_END = "# SDK dependency include buckets end."


def sdk_projects(root):
    """Read local identity and dependency include order from TETRO.project."""
    descriptor = json.loads((root / "TETRO.project").read_text(encoding="utf-8"))
    local = descriptor["name"]

    local = (
        "toolchain"
        if local == "tetro_toolchain"
        else local.lower().replace("-", "_").replace(".", "_")
    )

    # Toolchain supplies the common export and validation headers to every
    # dependent SDK. Its own repository reaches those headers through the local
    # bucket. Each release project then names its published include root.
    projects = [] if local == "toolchain" else ["toolchain"]
    for owners in descriptor["dependencies"].values():
        for repositories in owners.values():
            for project in repositories:
                project = project.lower().replace("-", "_").replace(".", "_")
                if project != local and project not in projects:
                    projects.append(project)

    return local, projects


def namespace_name(project):
    """Convert an SDK project identity to its C++ namespace root."""
    return "".join(word[:1].upper() + word[1:] for word in project.split("_"))


def configuration(projects):
    """Generate clang-format include buckets from the repository module."""
    source = CONFIGURATION.read_text(encoding="utf-8")
    begin = source.index(BUCKETS_BEGIN)
    end = source.index(BUCKETS_END, begin) + len(BUCKETS_END)
    categories = [
        BUCKETS_BEGIN,
        "IncludeCategories:",
        "  - Regex:      '^<.*\\.h>'",
        "    Priority:   1",
    ]

    priority = 2
    for project in projects:
        categories.extend(
            [
                "  - Regex:      '^\"" + re.escape(project) + "/'",
                "    Priority:   " + str(priority),
            ]
        )

        priority += 1

    categories.extend(
        [
            "  - Regex:      '^\".*\"'",
            "    Priority:   " + str(priority),
            "  - Regex:      '.*'",
            "    Priority:   " + str(priority + 1),
            BUCKETS_END,
        ]
    )

    return source[:begin] + "\n".join(categories) + source[end:]


def discover(root):
    files = []
    for directory in DIRECTORIES:
        owner = root / directory
        if owner.is_dir():
            files.extend(
                path
                for path in owner.rglob("*")
                if path.is_file() and path.suffix in EXTENSIONS
            )

    return sorted(files)


def select(root, names):
    files = []
    for name in names:
        path = (root / name).resolve()
        if not path.is_relative_to(root):
            raise ValueError(f"Source path leaves the workspace: {name}")

        if not path.is_file() or path.suffix not in EXTENSIONS:
            raise ValueError(f"Expected one C or C++ source file: {name}")

        files.append(path)

    return sorted(set(files))


def format_batch(arguments):
    """Format and check one independent batch, retaining source order."""
    files, root, project, namespace_roots, configuration, comment_checks = arguments
    if comment_checks:
        from comment_quality import classify_comments

    analyses = {path: canonicalize_source(path, root, project) for path in files}
    formatted = subprocess.run(
        [
            CLANG_FORMAT,
            "--Werror",
            "--fail-on-incomplete-format",
            "--fallback-style=none",
            "--style=file:" + str(configuration),
            "-i",
            *map(str, files),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )

    results = []
    for path in files:
        analysis = format_source(path, analyses[path])
        source, code = analysis.source, analysis.code
        errors = source_errors(path, root, project, namespace_roots, analysis)
        if comment_checks:
            errors.extend(comment_errors(path, analysis))
        verdicts = (
            classify_comments(path, source, analysis.comments, code)
            if comment_checks
            else []
        )

        results.append((path, source, code, errors, verdicts))

    return formatted.returncode, formatted.stdout, formatted.stderr, results


def main():
    parser = argparse.ArgumentParser(
        description="Format the complete source tree or selected exact files."
    )

    parser.add_argument(
        "--all",
        action="store_true",
        help="explicitly format every source file",
    )

    parser.add_argument(
        "--check",
        action="store_true",
        help="format and check normally, printing only the summary; failures still return nonzero",
    )

    parser.add_argument(
        "--export-configuration",
        metavar="PATH",
        help="write the generated clang-format configuration inside the workspace",
    )

    parser.add_argument(
        "--no_comment_checks",
        action="store_true",
        help="format and enforce source policy without reviewing comments",
    )

    parser.add_argument("files", nargs="*", help="exact source files to format")

    arguments = parser.parse_args()
    comment_checks = not arguments.no_comment_checks
    if comment_checks:
        from comment_quality import diagnostic, summary

    root = Path(os.environ.get("BUILD_WORKSPACE_DIRECTORY", Path.cwd())).resolve()
    os.chdir(root)
    try:
        if (root / "toolchain.json").exists():
            raise ValueError(
                "Toolchain source policy owns exceptional project paths. "
                "Remove toolchain.json and register approved paths in Toolchain"
            )

        local_project, dependency_projects = sdk_projects(root)
        expected_configuration = configuration(dependency_projects)
        namespace_roots = {
            namespace_name(project) for project in [local_project] + dependency_projects
        }
    except (OSError, SyntaxError, ValueError) as error:
        parser.error(str(error))

    if arguments.export_configuration:
        if arguments.all or arguments.files or arguments.check:
            parser.error("--export-configuration selects one generated output")

        destination = (root / arguments.export_configuration).resolve()
        if not destination.is_relative_to(root):
            parser.error("Generated configuration path leaves the workspace")

        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(expected_configuration, encoding="utf-8", newline="\n")
        print(
            "Generated format configuration at "
            + destination.relative_to(root).as_posix()
            + "."
        )

        return 0

    if arguments.all and arguments.files:
        parser.error("--all selects the complete mutable source set")

    if arguments.all or not arguments.files:
        files = discover(root)
    else:
        try:
            files = select(root, arguments.files)
        except ValueError as error:
            parser.error(str(error))

    if not files:
        parser.error("the selected source set is empty")

    errors = []
    warnings = []
    comment_verdicts = []
    parsed = {}

    with tempfile.TemporaryDirectory(prefix="toolchain-format-") as temporary:
        generated = Path(temporary) / ".clang-format"
        generated.write_text(expected_configuration, encoding="utf-8", newline="\n")

        # Batches amortize Python and Clang startup across at least 32 files
        # per worker. Exact small selections execute the same function directly.
        workers = min(4, os.cpu_count() or 1, max(1, len(files) // 32))
        batches = [
            (
                files[index::workers],
                root,
                local_project,
                namespace_roots,
                generated,
                comment_checks,
            )
            for index in range(workers)
        ]

        if workers == 1:
            batches = [format_batch(batches[0])]
        else:
            from concurrent.futures import ProcessPoolExecutor

            with ProcessPoolExecutor(max_workers=workers) as processes:
                batches = list(processes.map(format_batch, batches))

    format_failures = 0
    tool_output = []
    results = []
    for status, stdout, stderr, batch in batches:
        format_failures += bool(status)
        tool_output.extend(output.rstrip() for output in (stdout, stderr) if output)
        results.extend(batch)

    for path, source, code, findings, verdicts in sorted(results):
        parsed[path] = (source, code)
        errors.extend(findings)
        comment_verdicts.extend(verdicts)
        for verdict in verdicts:
            if verdict.decision == "Reject":
                errors.append(diagnostic(verdict))
            elif verdict.decision == "Warn":
                warnings.append(diagnostic(verdict))

    implementations = [path for path in files if path.suffix == ".cpp"]
    if implementations:
        candidates = files if arguments.all or not arguments.files else discover(root)
        errors.extend(
            duplicate_implementation_type_errors(
                [path for path in candidates if path.suffix == ".cpp"],
                implementations,
                parsed,
            )
        )

    failed = bool(format_failures or warnings or errors)
    stream = sys.stderr if failed else sys.stdout
    if not arguments.check:
        diagnostics = tool_output + warnings + errors
        if diagnostics:
            print("\n".join(diagnostics), file=stream, flush=True)

    report = [
        "Format summary:",
        f"  Files: {len(files)}",
        f"  Violations: {len(errors) + len(warnings)} "
        f"(errors: {len(errors)}, warnings: {len(warnings)})",
        f"  Clang-format failures: {format_failures}",
    ]
    if comment_checks:
        report.append(summary(comment_verdicts))

    report.append(f"Elapsed: {time.perf_counter() - STARTED:.3f} s")
    print("\n".join(report), file=stream, flush=True)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
