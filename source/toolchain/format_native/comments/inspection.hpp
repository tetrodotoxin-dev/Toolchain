// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/comments/verdict.hpp"

#include <string_view>

namespace Toolchain::FormatNative::Comments {
// Inspection combines comment scores with coverage checks for a complete file. Missing type or
// constructor comments still produce a review result, so an empty comment list cannot bypass the
// required documentation.
class Inspection {
 public:
  struct Issue {
    unsigned line;
    std::string message;
  };

  struct Result {
    std::vector<Verdict> verdicts;
    std::vector<Issue> issues;
  };

  static auto collect(std::string_view path, std::string_view source) -> Result;
};

}  // namespace Toolchain::FormatNative::Comments
