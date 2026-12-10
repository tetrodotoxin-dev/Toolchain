// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/application.hpp"

#include "toolchain/format_native/buffer.hpp"
#include "toolchain/format_native/commands.hpp"
#include "toolchain/format_native/configuration.hpp"
#include "toolchain/format_native/inventory.hpp"
#include "toolchain/format_native/layout.hpp"
#include "toolchain/format_native/options.hpp"
#include "toolchain/format_native/selection.hpp"
#include "toolchain/format_native/work.hpp"

#include <chrono>
#include <iomanip>
#include <iostream>
#include <string>
#include <vector>

using namespace Toolchain::FormatNative;

static auto usage() -> void {
  std::cout << "Usage: format_native [--all] [--check] [--dry-run] [--jobs N] "
               "[--style FILE] [--compile-commands DIRECTORY] [--header-budget-ms N] "
               "[--no_comment_checks] "
               "[FILE_OR_DIRECTORY...] [-- COMPILER_ARGS...]\n"
               "       format_native [--style FILE] --export-configuration PATH\n"
               "       format_native [--style FILE] --stdin FILE\n"
               "Default and --all: discover workspace sources.\n"
               "Recursive scans skip validation/data; select fixtures explicitly to format them.\n"
               "--check: apply formatting and print only the summary.\n"
               "--dry-run: report differences without writing files.\n";
}

auto Application::run(int count, const char* arguments[]) -> int {
  const auto started = std::chrono::steady_clock::now();
  Options options;
  std::string error;
  if (!Options::parse(count, arguments, options, error)) {
    std::cerr << error << '\n';
    return 2;
  }

  if (options.help) {
    usage();
    return 0;
  }

  std::string root;
  if (!Selection::workspace(root, error)) {
    std::cerr << error << '\n';
    return 2;
  }

  Configuration configuration;
  if (!Configuration::load(root, options.configuration, configuration, error)) {
    std::cerr << error << '\n';
    return 2;
  }

  Layout layout;
  if (!Layout::load(configuration.get_source(), layout, error)) {
    std::cerr << error << '\n';
    return 2;
  }

  if (!options.export_configuration.empty()) {
    if (!configuration.write(options.export_configuration, error)) {
      std::cerr << error << '\n';
      return 2;
    }

    std::cout << "Generated format configuration at " << options.export_configuration << ".\n";
    return 0;
  }

  if (!options.input.empty()) {
    return Buffer::run(root, options, layout);
  }

  std::vector<std::string> files;
  if (!Selection::resolve(root, options.requested, files, error)) {
    std::cerr << error << '\n';
    return 2;
  }

  if (files.empty()) {
    std::cerr << "No .c, .h, .cpp or .hpp files were selected\n";
    return 2;
  }

  std::vector<std::vector<std::string>> commands;
  if (!Commands::load(options.database, files, options.compiler_arguments, commands, error)) {
    std::cerr << error << '\n';
    return 2;
  }

  auto results = Work::run(
      files, commands, layout, options.dry_run, options.jobs, options.header_budget_ms,
      options.comment_checks, options.check);
  Inventory::check(root, files, results);

  std::size_t changed = 0;
  std::size_t failed = 0;
  std::size_t findings = 0;
  std::size_t warnings = 0;
  Comments::Statistics comments;
  for (const Work::Result& result : results) {
    changed += result.changed;
    failed += result.failed;
    findings += result.report.size();
    warnings += result.report.warnings();
    comments.merge(result.report.comments());
    if (!options.check) {
      result.report.print();
    }
  }

  const auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(
      std::chrono::steady_clock::now() - started);
  std::cout << "Native format: " << files.size() << " files, " << changed
            << (options.dry_run ? " differ, " : " formatted, ") << findings << " findings\n"
            << "Violations: " << findings << " (errors: " << findings - warnings
            << ", warnings: " << warnings << ")\n";
  if (options.comment_checks) {
    std::cout << "Comment quality:\n  Scanned: " << comments.scanned
              << "\n  Approved: " << comments.approved << "\n  Warning: " << comments.warnings
              << "\n  Rejected: " << comments.rejected << "\n  Mean comment score: " << std::fixed
              << std::setprecision(2) << comments.mean() << "/100\n";
  }

  std::cout << "Elapsed: " << elapsed.count() << " ms\n";
  return findings == 0 && failed == 0 ? 0 : 1;
}
