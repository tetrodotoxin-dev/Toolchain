// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include <string>
#include <vector>

namespace Toolchain::FormatNative {
// Options records selected files, compiler arguments and execution mode. Reporting and writing have
// separate flags because `--check` still applies edits.
class Options {
 public:
  static auto parse(int count, const char* arguments[], Options& output, std::string& error)
      -> bool;

  std::vector<std::string> requested;
  std::vector<std::string> compiler_arguments;
  std::string configuration = "source/bazel/rules/.clang-format";
  std::string export_configuration;
  std::string database;
  std::string input;
  unsigned jobs = default_jobs;
  unsigned header_budget_ms = 0;
  bool all = false;
  bool check = false;
  bool dry_run = false;
  bool comment_checks = true;
  bool help = false;

 private:
  static constexpr unsigned default_jobs = 16;
};

}  // namespace Toolchain::FormatNative
