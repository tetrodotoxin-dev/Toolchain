// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include <string>
#include <vector>

namespace Toolchain::FormatNative {

// Selection discovers C and C++ inputs or expands explicit file and directory
// paths. Generated trees and symbolic links are excluded from recursive scans.
class Selection {
 public:
  // Workspace discovery uses source, validation, examples, tests and benchmarks.
  // Bazel's workspace directory also anchors explicit relative paths.
  static auto resolve(
      const std::vector<std::string>& requested,
      std::vector<std::string>& files,
      std::string& error) -> bool;

  static auto gather(
      const std::vector<std::string>& requested,
      std::vector<std::string>& files,
      std::string& error) -> bool;
};

}  // namespace Toolchain::FormatNative
