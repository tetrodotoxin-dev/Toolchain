// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/pch.hpp"
#include "toolchain/format_native/report.hpp"

#include <string>
#include <vector>

namespace Toolchain::FormatNative {

// Aliases expands type shortcuts at the declarations that reference them.
//
// Public associated types and typedefs in C headers define API vocabulary and
// retain their spelling. Pointer and array aliases need author review because
// their qualifiers belong to the declaration. Expanding const Ptr, for example,
// changes which part of a pointer is const.
// Aliases selected within preprocessor branches retain their names when shared
// code uses them, so a host run cannot rewrite another platform's type choice.
class Aliases : public clang::ast_matchers::MatchFinder::MatchCallback {
 public:
  auto run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void override;
  auto collect(
      const std::string& path,
      const std::string& source,
      const clang::ASTContext& context,
      clang::tooling::Replacements& replacements,
      Report& report) const -> void;

 private:
  std::vector<const clang::TypedefNameDecl*> declarations;
  std::vector<clang::TypeLoc> uses;
};

}  // namespace Toolchain::FormatNative
