// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/pch.hpp"
#include "toolchain/format_native/report.hpp"

#include <vector>

namespace Toolchain::FormatNative {

// Callbacks reports inline lambdas so their captures and behavior can be
// reviewed at a named declaration before use.
class Callbacks : public clang::ast_matchers::MatchFinder::MatchCallback {
 public:
  auto run(const clang::ast_matchers::MatchFinder::MatchResult& match)
      -> void override;

  auto collect(clang::ASTContext& context, Report& report) const -> void;

 private:
  std::vector<const clang::LambdaExpr*> expressions;
};

}  // namespace Toolchain::FormatNative
