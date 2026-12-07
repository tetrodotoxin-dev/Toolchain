// # Toolchain
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/application.hpp"

#include "toolchain/format_native/layout.hpp"
#include "toolchain/format_native/selection.hpp"
#include "toolchain/format_native/work.hpp"

#include <algorithm>
#include <charconv>
#include <chrono>
#include <filesystem>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

using namespace Toolchain::FormatNative;

static auto usage() -> void {
  std::cout << "Usage: format_native [--check] [--dry-run] [--jobs N] "
               "[--style FILE] FILE_OR_DIRECTORY... [-- COMPILER_ARGS...]\n";
}

auto Application::run(int count, const char* arguments[]) -> int {
  const auto started = std::chrono::steady_clock::now();
  std::vector<std::string> requested;
  std::vector<std::string> compiler_arguments;
  std::string configuration = "source/bazel/rules/.clang-format";
  const unsigned capacity = std::thread::hardware_concurrency();
  unsigned jobs = std::min(4u, capacity == 0 ? 1u : capacity);
  bool check = false;
  bool dry_run = false;
  bool compiler_section = false;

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
    } else if (argument == "--style" && index + 1 < count) {
      configuration = arguments[++index];
    } else if (argument == "--jobs" && index + 1 < count) {
      const std::string requested_jobs(arguments[++index]);
      const auto parsed = std::from_chars(
          requested_jobs.data(), requested_jobs.data() + requested_jobs.size(),
          jobs);
      const bool complete =
          parsed.ptr == requested_jobs.data() + requested_jobs.size();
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
    std::cerr << "Formatting configuration is unavailable: " << configuration
              << '\n';
    return 2;
  }

  std::vector<std::string> files;
  std::string error;
  if (!Selection::gather(requested, files, error)) {
    std::cerr << error << '\n';
    return 2;
  }

  if (files.empty()) {
    std::cerr << "No .cpp or .hpp files were selected\n";
    return 2;
  }

  clang::format::FormatStyle style;
  if (!Layout::load(configuration, style, error)) {
    std::cerr << error << '\n';
    return 2;
  }

  if (compiler_arguments.empty()) {
    compiler_arguments = {"-std=c++23", "-xc++"};
  }

  const auto results =
      Work::run(files, compiler_arguments, style, dry_run, jobs);
  std::size_t changed = 0;
  std::size_t failed = 0;
  std::size_t findings = 0;
  for (const Work::Result& result : results) {
    changed += result.changed;
    failed += result.failed;
    findings += result.report.size();
    if (!check) {
      result.report.print();
    }
  }

  const auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(
      std::chrono::steady_clock::now() - started);
  std::cout << "Native format: " << files.size() << " files, " << changed
            << (dry_run ? " differ, " : " formatted, ") << findings
            << " findings, " << elapsed.count() << " ms\n";
  return findings == 0 && failed == 0 ? 0 : 1;
}
