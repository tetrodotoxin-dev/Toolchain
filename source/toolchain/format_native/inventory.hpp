// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/work.hpp"

#include <string>
#include <vector>

namespace Toolchain::FormatNative {

// Inventory detects implementation types defined by more than one source file.
// Selected definitions are checked against the repository's other CPP files,
// including files outside the current formatting selection.
class Inventory {
 public:
  static auto check(
      const std::string& root,
      const std::vector<std::string>& files,
      std::vector<Work::Result>& results) -> void;
};

}  // namespace Toolchain::FormatNative
