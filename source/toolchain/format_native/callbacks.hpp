// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/pch.hpp"
#include "toolchain/format_native/report.hpp"

#include <string>
#include <vector>

namespace Toolchain::FormatNative {

// Callbacks extracts inline lambdas using their parameter names.
// Unnamed parameters use callback. Existing declarations are never renamed,
// so the author resolves any name collision reported by the compiler.
class Callbacks : public clang::ast_matchers::MatchFinder::MatchCallback {
 public:
  auto run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void override;

  auto collect(
      const std::string& path,
      const std::string& source,
      clang::ASTContext& context,
      clang::tooling::Replacements& replacements,
      Report& report) const -> void;

 private:
  std::vector<const clang::LambdaExpr*> expressions;
};

}  // namespace Toolchain::FormatNative
