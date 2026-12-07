// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/pch.hpp"
#include "toolchain/format_native/report.hpp"

#include <vector>

namespace Toolchain::FormatNative {

// Conditions checks if expressions after resolving calls and parameter types.
// Const queries remain usable in compound checks when they expose no writable
// arguments or results.
class Conditions : public clang::ast_matchers::MatchFinder::MatchCallback {
 public:
  auto run(const clang::ast_matchers::MatchFinder::MatchResult& match)
      -> void override;

  auto collect(const clang::ASTContext& context, Report& report) const -> void;

 private:
  std::vector<const clang::IfStmt*> statements;
};

}  // namespace Toolchain::FormatNative
