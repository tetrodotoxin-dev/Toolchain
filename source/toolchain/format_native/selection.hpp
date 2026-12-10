// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include <string>
#include <vector>

namespace Toolchain::FormatNative {

// Selection discovers C and C++ inputs or expands explicit file and directory
// paths. Recursive scans preserve validation/data because fixtures may be malformed.
// Selecting a fixture file or directory explicitly opts into formatting it.
// Generated trees and symbolic links are excluded from recursive scans.
class Selection {
 public:
  // Bazel's workspace directory takes precedence over the invocation directory.
  static auto workspace(std::string& root, std::string& error) -> bool;

  // Empty selections discover source, validation, examples, tests and benchmarks.
  static auto resolve(
      const std::string& root,
      const std::vector<std::string>& requested,
      std::vector<std::string>& files,
      std::string& error) -> bool;

  static auto gather(
      const std::string& root,
      const std::vector<std::string>& requested,
      std::vector<std::string>& files,
      std::string& error) -> bool;
};

}  // namespace Toolchain::FormatNative
