// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/pch.hpp"
#include "toolchain/format_native/report.hpp"

#include <string>

namespace Toolchain::FormatNative {

// Directives separates preprocessor branches and macro groups with blank lines.
// Continued directives and adjacent include guards must remain together because
// their line boundaries affect preprocessing.
class Directives {
 public:
  static auto collect(
      const std::string& path,
      const std::string& source,
      const clang::ASTContext& context,
      clang::tooling::Replacements& replacements,
      Report& report) -> void;
};

}  // namespace Toolchain::FormatNative
