// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/pch.hpp"
#include "toolchain/format_native/report.hpp"

#include <string>
#include <vector>

namespace Toolchain::FormatNative {
// Structure matches source ownership to its file, namespace and primary type. Public headers
// publish their owning type. Implementation imports stop at the project and module so names retain
// the remaining namespace qualification.
class Structure : public clang::ast_matchers::MatchFinder::MatchCallback {
 public:
  static auto observe(
      clang::Preprocessor& preprocessor,
      const std::string& path,
      const std::string& source,
      Report& report) -> void;
  auto run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void override;
  auto collect(
      const std::string& path,
      const clang::ASTContext& context,
      clang::Preprocessor& preprocessor,
      Report& report) const -> void;

 private:
  std::vector<const clang::NamespaceDecl*> namespaces;
  std::vector<const clang::UsingDirectiveDecl*> imports;
  std::vector<const clang::UsingDecl*> selections;
  std::vector<const clang::NamespaceAliasDecl*> shortcuts;
  std::vector<const clang::TagDecl*> records;
  std::vector<const clang::FunctionDecl*> functions;
};

}  // namespace Toolchain::FormatNative
