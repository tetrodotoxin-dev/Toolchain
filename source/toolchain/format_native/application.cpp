// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/application.hpp"

#include "toolchain/format_native/commands.hpp"
#include "toolchain/format_native/layout.hpp"
#include "toolchain/format_native/selection.hpp"
#include "toolchain/format_native/work.hpp"

#include <algorithm>
#include <charconv>
#include <chrono>
#include <filesystem>
#include <iomanip>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

using namespace Toolchain::FormatNative;

static auto usage() -> void {
  std::cout << "Usage: format_native [--check] [--dry-run] [--jobs N] "
               "[--style FILE] [--compile-commands DIRECTORY] [--header-budget-ms N] "
               "[--no_comment_checks] "
               "FILE_OR_DIRECTORY... [-- COMPILER_ARGS...]\n";
}

auto Application::run(int count, const char* arguments[]) -> int {
  const auto started = std::chrono::steady_clock::now();
  std::vector<std::string> requested;
  std::vector<std::string> compiler_arguments;
  std::string configuration = "source/bazel/rules/.clang-format";
  std::string database;
  const unsigned capacity = std::thread::hardware_concurrency();
  unsigned jobs = std::min(4u, capacity == 0 ? 1u : capacity);
  unsigned header_budget_ms = 200;
  bool check = false;
  bool dry_run = false;
  bool compiler_section = false;
  bool comment_checks = true;

  for (int index = 1; index < count; ++index) {
    const std::string argument(arguments[index]);
    if (argument == "--help") {
      usage();
      return 0;
    }

    if (argument == "--" && !compiler_section) {
      compiler_section = true;
      continue;
    }

    if (compiler_section) {
      compiler_arguments.push_back(argument);
    } else if (argument == "--check") {
      check = true;
      dry_run = true;
    } else if (argument == "--dry-run") {
      dry_run = true;
    } else if (argument == "--no_comment_checks") {
      comment_checks = false;
    } else if (argument == "--style" && index + 1 < count) {
      configuration = arguments[++index];
    } else if (argument == "--compile-commands" && index + 1 < count) {
      database = arguments[++index];
    } else if (argument == "--header-budget-ms" && index + 1 < count) {
      const std::string requested_budget(arguments[++index]);
      const auto parsed = std::from_chars(
          requested_budget.data(), requested_budget.data() + requested_budget.size(),
          header_budget_ms);
      if (parsed.ec != std::errc() ||
          parsed.ptr != requested_budget.data() + requested_budget.size() ||
          header_budget_ms == 0) {
        std::cerr << "Expected a positive header budget in milliseconds\n";
        return 2;
      }
    } else if (argument == "--jobs" && index + 1 < count) {
      const std::string requested_jobs(arguments[++index]);
      const auto parsed = std::from_chars(
          requested_jobs.data(), requested_jobs.data() + requested_jobs.size(), jobs);
      const bool complete = parsed.ptr == requested_jobs.data() + requested_jobs.size();
      const bool valid_number = parsed.ec == std::errc();
      if (!valid_number || !complete || jobs == 0) {
        std::cerr << "Expected a positive worker count after --jobs\n";
        return 2;
      }
    } else if (argument.starts_with("--")) {
      std::cerr << "Unknown option: " << argument << '\n';
      return 2;
    } else {
      requested.push_back(argument);
    }
  }

  if (requested.empty()) {
    usage();
    return 2;
  }

  if (!std::filesystem::is_regular_file(configuration)) {
    std::cerr << "Formatting configuration is unavailable: " << configuration << '\n';
    return 2;
  }

  std::vector<std::string> files;
  std::string error;
  if (!Selection::gather(requested, files, error)) {
    std::cerr << error << '\n';
    return 2;
  }

  if (files.empty()) {
    std::cerr << "No .c, .h, .cpp or .hpp files were selected\n";
    return 2;
  }

  Layout layout;
  if (!Layout::load(configuration, layout, error)) {
    std::cerr << error << '\n';
    return 2;
  }

  std::vector<std::vector<std::string>> commands;
  if (!Commands::load(database, files, compiler_arguments, commands, error)) {
    std::cerr << error << '\n';
    return 2;
  }

  const auto results =
      Work::run(files, commands, layout, dry_run, jobs, header_budget_ms, comment_checks);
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
    if (!check) {
      result.report.print();
    }
  }

  const auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(
      std::chrono::steady_clock::now() - started);
  std::cout << "Native format: " << files.size() << " files, " << changed
            << (dry_run ? " differ, " : " formatted, ") << findings << " findings\n"
            << "Violations: " << findings << " (errors: " << findings - warnings
            << ", warnings: " << warnings << ")\n";
  if (comment_checks) {
    std::cout << "Comment quality:\n  Scanned: " << comments.scanned
              << "\n  Approved: " << comments.approved << "\n  Warning: " << comments.warnings
              << "\n  Rejected: " << comments.rejected << "\n  Mean comment score: " << std::fixed
              << std::setprecision(2) << comments.mean() << "/100\n";
  }

  std::cout << "Elapsed: " << elapsed.count() << " ms\n";
  return findings == 0 && failed == 0 ? 0 : 1;
}
