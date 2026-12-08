// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include "toolchain/format_native/report.hpp"

#include <string>
#include <vector>

namespace Toolchain::FormatNative {

// Analysis parses one source file with its compiler arguments. Policy findings
// enter the report separately from the compiler's syntax diagnostics.
// A single parse produces the rewrites. The repository build validates their output.
class Analysis {
 public:
  static auto run(
      const std::string& path,
      const std::string& source,
      const std::vector<std::string>& compiler_arguments,
      std::string& rewritten,
      Report& report,
      unsigned header_budget_ms) -> bool;
};

}  // namespace Toolchain::FormatNative
