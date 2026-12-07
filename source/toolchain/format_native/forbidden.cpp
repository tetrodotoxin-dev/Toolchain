// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/forbidden.hpp"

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
        std::string(presumed.getFilename()) + ":" +
            std::to_string(presumed.getLine()),
        message);
  }
}

auto Forbidden::run(const clang::ast_matchers::MatchFinder::MatchResult& match)
    -> void {
  const auto* type = match.Nodes.getNodeAs<clang::TypeLoc>("forbidden_type");
  if (type != nullptr) {
    const bool wide = type->getType().getCanonicalType()->isWideCharType();
    if (wide) {
      add_location(
          wide_types,
          match.SourceManager->getExpansionLoc(type->getBeginLoc()));
    }
  }

  const auto* call = match.Nodes.getNodeAs<clang::CallExpr>("forbidden_call");
  if (call == nullptr) {
    return;
  }

  const clang::FunctionDecl* function = call->getDirectCallee();
  if (function != nullptr && function->getIdentifier() != nullptr &&
      function->getName() == "__builtin_unreachable") {
    add_location(
        unreachable_calls,
        match.SourceManager->getExpansionLoc(call->getBeginLoc()));
  }
}

auto Forbidden::collect(const clang::ASTContext& context, Report& report) const
    -> void {
  const clang::SourceManager& sources = context.getSourceManager();
  report_locations(
      sources, wide_types,
      "wchar_t and its aliases are forbidden; use UTF-8 or explicit U16 "
      "storage",
      report);
  report_locations(
      sources, unreachable_calls,
      "__builtin_unreachable is forbidden; handle the control flow explicitly",
      report);
}
