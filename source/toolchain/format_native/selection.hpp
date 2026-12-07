// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include <string>
#include <vector>

namespace Toolchain::FormatNative {

// Selection expands requested directories into unique C++ source files. It
// skips generated trees and symbolic links so each file has one writer.
class Selection {
 public:
  static auto gather(
      const std::vector<std::string>& requested,
      std::vector<std::string>& files,
      std::string& error) -> bool;
};

}  // namespace Toolchain::FormatNative
