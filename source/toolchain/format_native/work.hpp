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
class Work {
 public:
  struct Result {
    Report report;
    bool changed = false;
    bool failed = false;
  };

  static auto run(
      const std::vector<std::string>& files,
      const std::vector<std::vector<std::string>>& compiler_arguments,
      const Layout& layout,
      bool dry_run,
      unsigned jobs,
      unsigned header_budget_ms) -> std::vector<Result>;
};

}  // namespace Toolchain::FormatNative
