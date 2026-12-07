// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/callbacks.hpp"

#include "toolchain/format_native/pch.hpp"

#include <string>

using namespace Toolchain::FormatNative;

static auto inline_callback(
    clang::ASTContext& context,
    clang::DynTypedNode node) -> bool {
  const auto parents = context.getParents(node);
  if (parents.empty()) {
    return false;
  }

  const clang::DynTypedNode& parent = parents[0];
  if (parent.get<clang::VarDecl>() != nullptr) {
    return false;
  }

  if (parent.get<clang::CallExpr>() != nullptr ||
      parent.get<clang::ReturnStmt>() != nullptr) {
    return true;
  }

  const auto* assignment = parent.get<clang::BinaryOperator>();
  if (assignment != nullptr && assignment->isAssignmentOp()) {
    return false;
  }

  return inline_callback(context, parent);
}

auto Callbacks::run(const clang::ast_matchers::MatchFinder::MatchResult& match)
    -> void {
  const auto* expression = match.Nodes.getNodeAs<clang::LambdaExpr>("callback");
  if (expression != nullptr) {
    expressions.push_back(expression);
  }
}

auto Callbacks::collect(clang::ASTContext& context, Report& report) const
    -> void {
  const clang::SourceManager& sources = context.getSourceManager();
  for (const clang::LambdaExpr* expression : expressions) {
    if (!inline_callback(context, clang::DynTypedNode::create(*expression))) {
      continue;
    }

    const clang::PresumedLoc location =
        sources.getPresumedLoc(expression->getBeginLoc());
    if (!location.isValid()) {
      continue;
    }

    report.add(
        std::string(location.getFilename()) + ":" +
            std::to_string(location.getLine()),
        "assign lambda callbacks to named variables before use");
  }
}
