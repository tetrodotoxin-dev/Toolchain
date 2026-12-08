// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include <string>
#include <vector>

namespace Toolchain::FormatNative {

// Commands supplies the compiler flags for each selected source file.
// Response files and relative includes use the compilation directory. Headers
// inherit the configuration of a translation unit chosen by Clang.
// Bazel invocations discover the workspace's exported commands automatically.
class Commands {
 public:
  static auto load(
      const std::string& directory,
      const std::vector<std::string>& files,
      const std::vector<std::string>& extra,
      std::vector<std::vector<std::string>>& commands,
      std::string& error) -> bool;
};

}  // namespace Toolchain::FormatNative
