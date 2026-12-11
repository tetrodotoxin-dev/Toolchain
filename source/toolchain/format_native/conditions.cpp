// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/conditions.hpp"

#include "toolchain/format_native/pch.hpp"

#include <set>
#include <string>

using namespace Toolchain::FormatNative;

static auto location_of(const clang::SourceManager& sources, clang::SourceLocation location)
    -> std::string {
  const clang::PresumedLoc presumed = sources.getPresumedLoc(location);
  if (!presumed.isValid()) {
    return "<unknown>";
  }

  return std::string(presumed.getFilename()) + ":" + std::to_string(presumed.getLine());
}

static auto mutable_access(clang::QualType type) -> bool {
  const clang::CXXRecordDecl* record = type.getNonReferenceType()->getAsCXXRecordDecl();
  if (record == nullptr) {
    return false;
  }

  const clang::DeclContext* owner = record->getDeclContext();
  while (owner != nullptr) {
    const auto* name = llvm::dyn_cast<clang::NamespaceDecl>(owner);
    const bool access = name != nullptr && name->getName() == "Access";
    if (access) {
      return true;
    }

    owner = owner->getParent();
  }

  return false;
}

static auto writable_type(clang::QualType type) -> bool {
  if (mutable_access(type)) {
    return true;
  }

  const bool indirect = type->isPointerType() || type->isReferenceType();
  if (!indirect) {
    return false;
  }

  const clang::QualType target = type->getPointeeType();
  return !target.isConstQualified() || mutable_access(target);
}

static auto standard_comparison(const clang::FunctionDecl& function) -> bool {
  if (!function.isOverloadedOperator()) {
    return false;
  }

  switch (function.getOverloadedOperator()) {
  case clang::OO_EqualEqual:
  case clang::OO_ExclaimEqual:
  case clang::OO_Less:
  case clang::OO_Greater:
  case clang::OO_LessEqual:
  case clang::OO_GreaterEqual:
  case clang::OO_Spaceship:
    break;
  default:
    return false;
  }

  // Standard comparisons read their operands. The signature checks below still reject writable
  // parameters and results, including project Access values.
  for (const auto* scope = function.getDeclContext(); scope != nullptr;
       scope = scope->getParent()) {
    const auto* name = llvm::dyn_cast<clang::NamespaceDecl>(scope);
    if (name != nullptr && name->isStdNamespace()) {
      return true;
    }
  }

  return false;
}

static auto writable_call(const clang::CallExpr& call) -> bool {
  const clang::FunctionDecl* function = call.getDirectCallee();
  if (function == nullptr) {
    return true;
  }

  const auto* method = llvm::dyn_cast<clang::CXXMethodDecl>(function);
  const bool const_method = method != nullptr && method->isConst();
  const bool query = const_method || standard_comparison(*function);
  if (!query) {
    return true;
  }

  if (writable_type(function->getReturnType())) {
    return true;
  }

  for (const clang::ParmVarDecl* parameter : function->parameters()) {
    if (writable_type(parameter->getType())) {
      return true;
    }
  }

  return function->isVariadic();
}

static auto unevaluated(const clang::Stmt* expression) -> bool {
  return expression == nullptr || llvm::isa<clang::LambdaExpr>(expression) ||
         llvm::isa<clang::UnaryExprOrTypeTraitExpr>(expression) ||
         llvm::isa<clang::CXXNoexceptExpr>(expression);
}

static auto has_logical(const clang::Stmt* expression) -> bool {
  if (unevaluated(expression)) {
    return false;
  }

  const auto* binary = llvm::dyn_cast<clang::BinaryOperator>(expression);
  const bool logical = binary != nullptr && binary->isLogicalOp();
  if (logical) {
    return true;
  }

  const auto* overloaded = llvm::dyn_cast<clang::CXXOperatorCallExpr>(expression);
  if (overloaded != nullptr) {
    const clang::OverloadedOperatorKind operation = overloaded->getOperator();
    if (operation == clang::OO_AmpAmp || operation == clang::OO_PipePipe) {
      return true;
    }
  }

  for (const clang::Stmt* child : expression->children()) {
    if (has_logical(child)) {
      return true;
    }
  }

  return false;
}

static auto has_mutation(const clang::Stmt* expression) -> bool {
  if (unevaluated(expression)) {
    return false;
  }

  const auto* binary = llvm::dyn_cast<clang::BinaryOperator>(expression);
  const bool assignment = binary != nullptr && binary->isAssignmentOp();
  if (assignment) {
    return true;
  }

  const auto* unary = llvm::dyn_cast<clang::UnaryOperator>(expression);
  const bool increment = unary != nullptr && unary->isIncrementDecrementOp();
  if (increment) {
    return true;
  }

  const auto* overloaded = llvm::dyn_cast<clang::CXXOperatorCallExpr>(expression);
  if (overloaded != nullptr) {
    switch (overloaded->getOperator()) {
    case clang::OO_Equal:
    case clang::OO_PlusEqual:
    case clang::OO_MinusEqual:
    case clang::OO_StarEqual:
    case clang::OO_SlashEqual:
    case clang::OO_PercentEqual:
    case clang::OO_CaretEqual:
    case clang::OO_AmpEqual:
    case clang::OO_PipeEqual:
    case clang::OO_LessLessEqual:
    case clang::OO_GreaterGreaterEqual:
    case clang::OO_PlusPlus:
    case clang::OO_MinusMinus:
      return true;
    default:
      break;
    }
  }

  for (const clang::Stmt* child : expression->children()) {
    if (has_mutation(child)) {
      return true;
    }
  }

  return false;
}

static auto has_writable_call(const clang::Stmt* expression) -> bool {
  if (unevaluated(expression)) {
    return false;
  }

  const auto* call = llvm::dyn_cast<clang::CallExpr>(expression);
  const bool writable = call != nullptr && writable_call(*call);
  if (writable) {
    return true;
  }

  for (const clang::Stmt* child : expression->children()) {
    if (has_writable_call(child)) {
      return true;
    }
  }

  return false;
}

auto Conditions::run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void {
  const auto* statement = match.Nodes.getNodeAs<clang::IfStmt>("condition");
  if (statement != nullptr) {
    statements.push_back(statement);
  }
}

auto Conditions::collect(const clang::ASTContext& context, Report& report) const -> void {
  const clang::SourceManager& sources = context.getSourceManager();
  std::set<unsigned> reported;
  for (const clang::IfStmt* statement : statements) {
    const bool constexpr_check = statement->isConstexpr();
    const bool consteval_check = statement->isConsteval();
    if (constexpr_check || consteval_check) {
      continue;
    }

    const clang::Expr* condition = statement->getCond();
    if (has_mutation(condition)) {
      const unsigned location = statement->getIfLoc().getRawEncoding();
      if (!reported.insert(location).second) {
        continue;
      }

      report.add(
          location_of(sources, statement->getIfLoc()),
          "if conditions compare values; move assignments and increments to "
          "preceding statements");
      continue;
    }

    const bool compound = has_logical(condition);
    const bool writable = has_writable_call(condition);
    if (compound && writable) {
      const unsigned location = statement->getIfLoc().getRawEncoding();
      if (!reported.insert(location).second) {
        continue;
      }

      report.add(
          location_of(sources, statement->getIfLoc()),
          "compound if condition uses a writable or unproven call; evaluate "
          "it into a named result");
    }
  }
}
