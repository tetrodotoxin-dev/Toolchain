// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/pch.hpp"
#include "toolchain/format_native/report.hpp"

#include <string>
#include <vector>

namespace Toolchain::FormatNative {

// Memory keeps allocation and byte primitives inside their reviewed owners.
// Resolved references catch function aliases as well as direct calls.
class Memory : public clang::ast_matchers::MatchFinder::MatchCallback {
 public:
  static auto observe(clang::Preprocessor& preprocessor, Report& report) -> void;
  auto run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void override;
  auto collect(const std::string& path, const clang::ASTContext& context, Report& report) const
      -> void;

 private:
  std::vector<const clang::DeclRefExpr*> references;
  std::vector<const clang::Expr*> allocations;
};

}  // namespace Toolchain::FormatNative
