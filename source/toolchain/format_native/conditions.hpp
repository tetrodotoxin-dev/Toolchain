// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/pch.hpp"
#include "toolchain/format_native/report.hpp"

#include <vector>

namespace Toolchain::FormatNative {

// Conditions keeps state changes visible before compound if checks.
// Const queries remain usable only when their signatures expose no writable
// arguments or results. Unresolved calls require named results.
class Conditions : public clang::ast_matchers::MatchFinder::MatchCallback {
 public:
  auto run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void override;

  auto collect(const clang::ASTContext& context, Report& report) const -> void;

 private:
  std::vector<const clang::IfStmt*> statements;
};

}  // namespace Toolchain::FormatNative
