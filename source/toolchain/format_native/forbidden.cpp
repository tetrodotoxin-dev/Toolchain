// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/forbidden.hpp"

#include "toolchain/format_native/ownership.hpp"

#include <string>

using namespace Toolchain::FormatNative;

static auto add_location(
    std::vector<clang::SourceLocation>& locations,
    clang::SourceLocation location) -> void {
  for (const clang::SourceLocation existing : locations) {
    if (existing == location) {
      return;
    }
  }

  locations.push_back(location);
}

static auto report_locations(
    const clang::SourceManager& sources,
    const std::vector<clang::SourceLocation>& locations,
    const char* message,
    Report& report) -> void {
  for (const clang::SourceLocation location : locations) {
    const clang::PresumedLoc presumed = sources.getPresumedLoc(location);
    if (!presumed.isValid()) {
      continue;
    }

    report.add(
        std::string(presumed.getFilename()) + ":" + std::to_string(presumed.getLine()), message);
  }
}

auto Forbidden::run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void {
  const auto* text = match.Nodes.getNodeAs<clang::StringLiteral>("forbidden_string");
  if (text != nullptr && text->isWide()) {
    add_location(wide_literals, text->getBeginLoc());
  }

  const auto* character = match.Nodes.getNodeAs<clang::CharacterLiteral>("forbidden_character");
  if (character != nullptr && character->getKind() == clang::CharacterLiteralKind::Wide) {
    add_location(wide_literals, character->getBeginLoc());
  }

  const auto* field = match.Nodes.getNodeAs<clang::FieldDecl>("forbidden_field");
  if (field != nullptr && field->isMutable()) {
    add_location(mutable_declarations, field->getBeginLoc());
  }

  const auto* lambda = match.Nodes.getNodeAs<clang::LambdaExpr>("forbidden_lambda");
  if (lambda != nullptr) {

    // An explicit object parameter can make the call operator nonconst without
    // a mutable declaration. Sort uses that form for its recursive callback.
    const bool explicit_object = lambda->getCallOperator()->isExplicitObjectMemberFunction();
    const bool mutable_lambda = lambda->isMutable() && !explicit_object;
    if (mutable_lambda) {
      add_location(mutable_declarations, lambda->getBeginLoc());
    }
  }

  const auto* record = match.Nodes.getNodeAs<clang::TagDecl>("forbidden_forward");
  if (record != nullptr && !record->isThisDeclarationADefinition() && !record->isImplicit()) {
    const auto next = clang::Lexer::findNextToken(
        record->getEndLoc(), *match.SourceManager, match.Context->getLangOpts());
    if (next && next->is(clang::tok::semi)) {
      const Ownership owner(match.SourceManager->getFilename(record->getBeginLoc()).str());
      const bool opaque_style =
          record->getName() == "Style" &&
          owner.matches("toolchain", "source/toolchain/format_native/layout.hpp");
      if (!opaque_style) {
        add_location(forward_declarations, record->getBeginLoc());
      }
    }
  }

  const auto* type = match.Nodes.getNodeAs<clang::TypeLoc>("forbidden_type");
  if (type != nullptr) {
    const bool wide = type->getType().getCanonicalType()->isWideCharType();
    if (wide) {
      add_location(wide_types, match.SourceManager->getExpansionLoc(type->getBeginLoc()));
    }
  }

  const auto* call = match.Nodes.getNodeAs<clang::CallExpr>("forbidden_call");
  const auto* reference = match.Nodes.getNodeAs<clang::DeclRefExpr>("forbidden_reference");
  const clang::FunctionDecl* function = call == nullptr ? nullptr : call->getDirectCallee();
  if (reference != nullptr) {
    function = llvm::dyn_cast<clang::FunctionDecl>(reference->getDecl());
  }

  if (function == nullptr) {
    return;
  }

  if (function->getIdentifier() == nullptr) {
    return;
  }

  const auto name = function->getName();
  const bool unreachable =
      name == "__builtin_unreachable" || (name == "unreachable" && function->isInStdNamespace());
  bool assumption = false;
  const bool assumption_name = name == "__assume";
  const bool single_argument = call != nullptr ? call->getNumArgs() == 1 : false;
  if (assumption_name && single_argument) {
    clang::Expr::EvalResult result;
    if (call->getArg(0)->EvaluateAsInt(result, *match.Context)) {
      assumption = result.Val.getInt().isZero();
    }
  }

  if (unreachable || assumption) {
    const auto location = call != nullptr ? call->getBeginLoc() : reference->getBeginLoc();
    add_location(unreachable_calls, match.SourceManager->getExpansionLoc(location));
  }
}

auto Forbidden::collect(const clang::ASTContext& context, Report& report) const -> void {
  const clang::SourceManager& sources = context.getSourceManager();
  report_locations(
      sources, wide_types,
      "wchar_t and its aliases are forbidden; use UTF-8 or explicit U16 "
      "storage",
      report);
  report_locations(
      sources, unreachable_calls,
      "__builtin_unreachable is forbidden, as are std::unreachable and __assume(0); handle the "
      "control flow explicitly",
      report);
  report_locations(
      sources, wide_literals, "wide literals are forbidden; use UTF-8 or explicit U16 storage",
      report);
  report_locations(
      sources, mutable_declarations, "mutable is forbidden; make state changes explicit", report);
  report_locations(
      sources, forward_declarations,
      "forward declarations are forbidden; include the owning declaration", report);
}
