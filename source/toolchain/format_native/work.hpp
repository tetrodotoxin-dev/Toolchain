// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include "toolchain/format_native/layout.hpp"
#include "toolchain/format_native/report.hpp"

#include <string>
#include <vector>

namespace Toolchain::FormatNative {

// Work gives each file its own parser, findings and replacement output. Workers
// share only immutable compiler configurations and formatting style.
// All workers finish reading before changed files are written, so includes
// always see the input source rather than another worker's rewrites.
class Work {
 public:
  struct Result {
    Report report;
    bool changed = false;
    bool failed = false;
    std::string formatted;
  };

  // Format a buffer revision without writing it to disk. Editor clients
  // apply the returned text only while that revision is still current.
  static auto rewrite(
      const std::string& path,
      const std::string& source,
      const std::vector<std::string>& compiler_arguments,
      const Layout& layout,
      unsigned header_budget_ms,
      bool comment_checks,
      bool quiet) -> Result;

  static auto run(
      const std::vector<std::string>& files,
      const std::vector<std::vector<std::string>>& compiler_arguments,
      const Layout& layout,
      bool dry_run,
      unsigned jobs,
      unsigned header_budget_ms,
      bool comment_checks = true,
      bool quiet = false) -> std::vector<Result>;
};

}  // namespace Toolchain::FormatNative
