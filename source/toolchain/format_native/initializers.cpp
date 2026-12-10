// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/initializers.hpp"

#include <set>

using namespace Toolchain::FormatNative;

static auto constructor_range(const clang::Expr* expression) -> clang::SourceRange {

  // Uninstantiated constructor arguments can be untyped ParenListExpr nodes.
  // Their parentheses already have the required spelling.
  if (llvm::isa<clang::ParenListExpr>(expression)) {
    return {};
  }

  if (expression->getType()->isArrayType()) {
    return {};
  }

  expression = expression->IgnoreImplicit();

  const auto* constructor = llvm::dyn_cast<clang::CXXConstructExpr>(expression);
  if (constructor != nullptr) {
    if (constructor->isStdInitListInitialization()) {
      return {};
    }

    return constructor->getParenOrBraceRange();
  }

  const auto* list = llvm::dyn_cast<clang::InitListExpr>(expression);
  if (list == nullptr) {
    return {};
  }

  const auto* syntax = list->isSemanticForm() ? list->getSyntacticForm() : list;
  if (syntax == nullptr) {
    syntax = list;
  }

  if (syntax->hasDesignatedInit()) {
    return {};
  }

  const auto* record = expression->getType()->getAsCXXRecordDecl();
  if (record != nullptr) {

    // Parenthesized aggregate initialization does not extend a reference
    // member's temporary lifetime. Keep that author decision explicit.
    for (const auto* field : record->fields()) {
      if (field->getType()->isReferenceType()) {
        return {};
      }
    }
  }

  return {syntax->getLBraceLoc(), syntax->getRBraceLoc()};
}

struct InitializerEdit {
  clang::SourceRange range;
  std::string opening = "(";
  std::string closing = ")";
};

static auto construction_type(
    const clang::TypeSourceInfo& info,
    const std::string& source,
    const clang::ASTContext& context,
    const clang::tooling::Replacements& replacements) -> std::string {
  const auto range = info.getTypeLoc().getSourceRange();
  if (range.isInvalid() || range.getBegin().isMacroID() || range.getEnd().isMacroID()) {
    return {};
  }

  const auto& sources = context.getSourceManager();
  const unsigned first = sources.getFileOffset(range.getBegin());
  const unsigned last = sources.getFileOffset(
      clang::Lexer::getLocForEndOfToken(range.getEnd(), 0, sources, context.getLangOpts()));
  clang::tooling::Replacements local;
  for (const auto& edit : replacements) {
    if (first <= edit.getOffset() && edit.getOffset() + edit.getLength() <= last) {
      auto error = local.add(
          clang::tooling::Replacement(
              edit.getFilePath(), edit.getOffset() - first, edit.getLength(),
              edit.getReplacementText()));
      if (error) {
        llvm::consumeError(std::move(error));
        return {};
      }
    }
  }

  auto result = clang::tooling::applyAllReplacements(source.substr(first, last - first), local);
  if (!result) {
    llvm::consumeError(result.takeError());
    return {};
  }

  return *result;
}

auto Initializers::run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void {
  const auto* variable = match.Nodes.getNodeAs<clang::VarDecl>("object_initializer");
  if (variable != nullptr) {
    variables.push_back(variable);
  }

  const auto* field = match.Nodes.getNodeAs<clang::FieldDecl>("field_initializer");
  if (field != nullptr) {
    fields.push_back(field);
  }

  const auto* constructor =
      match.Nodes.getNodeAs<clang::CXXConstructorDecl>("constructor_initializer");
  if (constructor != nullptr) {
    constructors.push_back(constructor);
  }
}

auto Initializers::collect(
    const std::string& path,
    const std::string& source,
    const clang::ASTContext& context,
    clang::tooling::Replacements& replacements,
    Report& report) const -> void {
  if (!context.getLangOpts().CPlusPlus20) {
    return;
  }

  const auto& sources = context.getSourceManager();
  std::vector<InitializerEdit> ranges;
  const auto explicit_type = [&](const clang::DeclaratorDecl& declaration,
                                 clang::SourceRange range) {
    if (range.isInvalid()) {
      return;
    }

    const bool pointer = declaration.getType()->isPointerType();
    const unsigned first = sources.getFileOffset(range.getBegin());
    const unsigned last = sources.getFileOffset(range.getEnd());
    const bool empty = source.find_first_not_of(" \t\r\n", first + 1) == last;
    if (pointer) {
      ranges.push_back({range, empty ? " = nullptr" : " = (", empty ? "" : ")"});
      return;
    }

    const auto* info = declaration.getTypeSourceInfo();
    const std::string name =
        info == nullptr ? "" : construction_type(*info, source, context, replacements);
    if (name.empty()) {
      report.add(path, "initializer type requires manual review");
      return;
    }

    ranges.push_back({range, " = " + name + "(", ")"});
  };

  for (const auto* variable : variables) {
    if (variable->getInitStyle() != clang::VarDecl::ListInit ||
        variable->getType()->isArrayType()) {
      continue;
    }

    const auto range = constructor_range(variable->getInit());
    const bool empty =
        range.isValid() &&
        source.find_first_not_of(" \t\r\n", sources.getFileOffset(range.getBegin()) + 1) ==
            sources.getFileOffset(range.getEnd());
    if (empty) {
      explicit_type(*variable, range);
    } else {
      ranges.push_back({range});
    }
  }

  for (const auto* field : fields) {
    if (field->getType()->isArrayType()) {
      continue;
    }

    if (field->hasInClassInitializer() && field->getInClassInitStyle() == clang::ICIS_ListInit) {
      explicit_type(*field, constructor_range(field->getInClassInitializer()));
    }
  }

  for (const auto* constructor : constructors) {
    for (const auto* initializer : constructor->inits()) {
      if (!initializer->isWritten()) {
        continue;
      }

      const auto range = constructor_range(initializer->getInit());
      if (range.isValid()) {
        ranges.push_back(
            {clang::SourceRange(initializer->getLParenLoc(), initializer->getRParenLoc())});
      }
    }
  }

  std::set<unsigned> seen;
  for (const auto& edit : ranges) {
    const auto range = edit.range;
    if (range.isInvalid() || range.getBegin().isMacroID() || range.getEnd().isMacroID()) {
      continue;
    }

    const auto opening = clang::Lexer::getSourceText(
        clang::CharSourceRange::getTokenRange(range.getBegin(), range.getBegin()), sources,
        context.getLangOpts());
    if (opening != "{") {
      continue;
    }

    const bool first_range = seen.insert(range.getBegin().getRawEncoding()).second;
    if (!first_range) {
      continue;
    }

    auto pending = replacements;
    llvm::Error first = pending.add(
        clang::tooling::Replacement(
            path, sources.getFileOffset(range.getBegin()), 1, edit.opening));
    llvm::Error second = pending.add(
        clang::tooling::Replacement(path, sources.getFileOffset(range.getEnd()), 1, edit.closing));
    const bool first_failed = bool(first);
    const bool second_failed = bool(second);
    if (first_failed || second_failed) {
      report.add(
          path, "initializer rewrite failed: " +
                    llvm::toString(llvm::joinErrors(std::move(first), std::move(second))));
      continue;
    }

    replacements = std::move(pending);
  }
}
