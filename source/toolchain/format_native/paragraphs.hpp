// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/pch.hpp"
#include "toolchain/format_native/report.hpp"

#include <string>
#include <vector>

namespace Toolchain::FormatNative {

// Paragraphs groups declarations, statements and a final block within each
// scope. Comments and completed braced constructs start a new paragraph.
class Paragraphs : public clang::ast_matchers::MatchFinder::MatchCallback {
 public:
  auto run(const clang::ast_matchers::MatchFinder::MatchResult& match)
      -> void override;

  auto collect(
      const std::string& path,
      const std::string& source,
      const clang::ASTContext& context,
      clang::tooling::Replacements& replacements,
      Report& report) const -> void;

 private:
  std::vector<const clang::CompoundStmt*> scopes;
};

}  // namespace Toolchain::FormatNative
