// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/pch.hpp"
#include "toolchain/format_native/report.hpp"

#include <string>
#include <vector>

namespace Toolchain::FormatNative {

// Types replaces numeric spellings with the project's fixed-width types. It
// gives int and long their project meanings even when the host uses another
// width. Alias definitions keep their spelling to establish those types.
// Projects report missing or shadowed canonical declarations. Standalone
// snippets retain host spellings until a canonical declaration is supplied.
class Types : public clang::ast_matchers::MatchFinder::MatchCallback {
 public:
  auto run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void override;

  auto collect(
      const std::string& path,
      const std::string& source,
      const clang::ASTContext& context,
      clang::tooling::Replacements& replacements,
      Report& report) const -> void;

 private:
  std::vector<clang::TypeLoc> uses;
  std::vector<const clang::TypedefNameDecl*> declarations;
  std::vector<const clang::TypedefNameDecl*> aliases;
};

}  // namespace Toolchain::FormatNative
