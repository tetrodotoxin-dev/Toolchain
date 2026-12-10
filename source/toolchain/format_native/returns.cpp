// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/returns.hpp"

#include <set>

using namespace Toolchain::FormatNative;

static auto suffix_end(const clang::FunctionProtoTypeLoc& type, const clang::ASTContext& context)
    -> clang::SourceLocation {
  const auto& sources = context.getSourceManager();
  const auto& language = context.getLangOpts();
  auto end = type.getRParenLoc();
  while (true) {
    const auto next = clang::Lexer::findNextToken(end, sources, language);
    if (!next) {
      return {};
    }

    const auto spelling = clang::Lexer::getSpelling(*next, sources, language);
    if (spelling == "const" || spelling == "volatile" ||
        next->isOneOf(clang::tok::amp, clang::tok::ampamp)) {
      end = next->getLocation();
      continue;
    }

    if (spelling == "noexcept") {
      const auto range = type.getExceptionSpecRange();
      end = range.isValid() ? range.getEnd() : next->getLocation();
      continue;
    }

    if (next->is(clang::tok::comma)) {
      return {};
    }

    return clang::Lexer::getLocForEndOfToken(end, 0, sources, language);
  }
}

auto Returns::run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void {
  const auto* function = match.Nodes.getNodeAs<clang::FunctionDecl>("function_return");
  if (function != nullptr) {
    functions.push_back(function);
  }
}

auto Returns::collect(
    const std::string& path,
    const std::string& source,
    const clang::ASTContext& context,
    clang::tooling::Replacements& replacements,
    Report& report) const -> void {
  if (!context.getLangOpts().CPlusPlus) {
    return;
  }

  const auto& sources = context.getSourceManager();
  const auto& language = context.getLangOpts();
  std::set<unsigned> seen;
  for (const auto* function : functions) {

    // Global .h functions retain C syntax when their header is parsed as C++.
    // Fusion headers use namespaces for their additional C++ interface.
    const bool c_header = path.ends_with(".h");
    const bool global_function = function->getDeclContext()->isTranslationUnit();
    if (c_header && global_function) {
      continue;
    }

    const bool implicit = function->isImplicit();
    const bool c_linkage = function->isExternC();
    const bool special = llvm::isa<clang::CXXConstructorDecl>(function) ||
                         llvm::isa<clang::CXXDestructorDecl>(function) ||
                         llvm::isa<clang::CXXConversionDecl>(function);
    if (implicit || c_linkage || special) {
      continue;
    }

    const auto* info = function->getTypeSourceInfo();
    if (info == nullptr) {
      continue;
    }

    const auto type = info->getTypeLoc().getAs<clang::FunctionProtoTypeLoc>();
    if (!type || type.getTypePtr()->hasTrailingReturn()) {
      continue;
    }

    const auto range = function->getReturnTypeSourceRange();
    if (range.isInvalid() || range.getBegin().isMacroID() || range.getEnd().isMacroID()) {
      continue;
    }

    unsigned first = sources.getFileOffset(range.getBegin());
    clang::Token prefix_token;
    auto prefix_location = sources.getExpansionLoc(function->getBeginLoc());
    std::vector<clang::Token> prefix_tokens;
    while (prefix_location.isValid() && sources.getFileOffset(prefix_location) < first) {
      if (clang::Lexer::getRawToken(prefix_location, prefix_token, sources, language, true)) {
        break;
      }

      prefix_tokens.push_back(prefix_token);

      const auto next = clang::Lexer::findNextToken(prefix_token.getLocation(), sources, language);
      prefix_location = next ? next->getLocation() : clang::SourceLocation();
    }

    for (auto token = prefix_tokens.rbegin(); token != prefix_tokens.rend(); ++token) {
      const auto spelling = clang::Lexer::getSpelling(*token, sources, language);
      if (spelling != "const" && spelling != "volatile") {
        break;
      }

      first = sources.getFileOffset(token->getLocation());
    }

    const unsigned last = sources.getFileOffset(
        clang::Lexer::getLocForEndOfToken(range.getEnd(), 0, sources, language));
    const auto name = function->getNameInfo().getBeginLoc();
    if (last > sources.getFileOffset(name)) {
      continue;
    }

    const bool first_declaration = seen.insert(first).second;
    if (!first_declaration) {
      continue;
    }

    if (source.substr(first, last - first) == "auto") {
      continue;
    }

    const auto insertion = suffix_end(type, context);
    if (insertion.isInvalid() || insertion.isMacroID()) {
      report.add(path, "function return declaration requires manual review");
      continue;
    }

    clang::tooling::Replacements local;
    clang::tooling::Replacements pending;
    bool valid = true;
    for (const auto& edit : replacements) {
      const unsigned start = edit.getOffset();
      const unsigned finish = start + edit.getLength();
      llvm::Error failure = llvm::Error::success();
      if (first <= start && finish <= last) {
        failure = local.add(
            clang::tooling::Replacement(
                path, start - first, edit.getLength(), edit.getReplacementText()));
      } else {
        failure = pending.add(edit);
      }

      if (failure) {
        report.add(path, "return type rewrite failed: " + llvm::toString(std::move(failure)));
        valid = false;
        break;
      }
    }

    if (!valid) {
      continue;
    }

    // Numeric and alias rewrites have already resolved the original type.
    // Move those edits with it instead of emitting an intermediate spelling.
    auto result = clang::tooling::applyAllReplacements(source.substr(first, last - first), local);
    if (!result) {
      report.add(path, "return type rewrite failed: " + llvm::toString(result.takeError()));
      continue;
    }

    llvm::Error prefix =
        pending.add(clang::tooling::Replacement(path, first, last - first, "auto"));
    llvm::Error suffix = pending.add(
        clang::tooling::Replacement(path, sources.getFileOffset(insertion), 0, " -> " + *result));
    const bool prefix_failed = bool(prefix);
    const bool suffix_failed = bool(suffix);
    if (prefix_failed || suffix_failed) {
      report.add(
          path, "return type rewrite failed: " +
                    llvm::toString(llvm::joinErrors(std::move(prefix), std::move(suffix))));
      continue;
    }

    replacements = std::move(pending);
  }
}
