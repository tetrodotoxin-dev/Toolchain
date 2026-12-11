// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include "toolchain/format_native/report.hpp"

#include <cstddef>
#include <string>
#include <vector>

namespace Toolchain::FormatNative {
// Analysis parses one source file with its compiler arguments. A single parse produces semantic
// rewrites. The repository build validates their output. Quiet mode suppresses compiler diagnostics
// while preserving parse failures.
class Analysis {
 public:
  static auto run(
      const std::string& path,
      const std::string& source,
      const std::vector<std::string>& compiler_arguments,
      std::string& rewritten,
      Report& report,
      std::size_t& header_parse_ms,
      bool quiet = false) -> bool;
};

}  // namespace Toolchain::FormatNative
