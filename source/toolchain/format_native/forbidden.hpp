// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/pch.hpp"
#include "toolchain/format_native/report.hpp"

#include <vector>

namespace Toolchain::FormatNative {

// Forbidden rejects `wchar_t`, wide literals, `mutable` and unreachable assertions.
// Resolved declarations keep aliases and function pointers from hiding the
// forbidden type or operation. Forward declarations require the owning header.
class Forbidden : public clang::ast_matchers::MatchFinder::MatchCallback {
 public:
  auto run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void override;

  auto collect(const clang::ASTContext& context, Report& report) const -> void;

 private:
  std::vector<clang::SourceLocation> wide_types;
  std::vector<clang::SourceLocation> unreachable_calls;
  std::vector<clang::SourceLocation> wide_literals;
  std::vector<clang::SourceLocation> mutable_declarations;
  std::vector<clang::SourceLocation> forward_declarations;
};

}  // namespace Toolchain::FormatNative
