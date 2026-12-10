// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/callbacks.hpp"

#include <algorithm>
#include <map>
#include <set>
#include <string>
#include <utility>

using namespace Toolchain::FormatNative;

struct CallbackSite {
  clang::SourceLocation statement;
  std::string name = "callback";
  bool inline_use = false;
  bool break_before = false;
  bool constant = false;
};

template <typename call_type>
static auto parameter_name(
    const call_type& call,
    const clang::FunctionDecl* function,
    const clang::LambdaExpr& expression,
    const clang::SourceManager& sources,
    unsigned offset = 0) -> std::string {
  if (function == nullptr) {
    return "callback";
  }

  for (unsigned index = offset; index < call.getNumArgs(); ++index) {
    const clang::Expr* argument = call.getArg(index);
    const bool before =
        sources.isBeforeInTranslationUnit(expression.getBeginLoc(), argument->getBeginLoc());
    const bool after =
        sources.isBeforeInTranslationUnit(argument->getEndLoc(), expression.getEndLoc());
    if (before || after || index - offset >= function->getNumParams()) {
      continue;
    }

    const std::string name = function->getParamDecl(index - offset)->getNameAsString();
    return name.empty() ? "callback" : name;
  }

  return "callback";
}

static auto callback_site(clang::ASTContext& context, const clang::LambdaExpr& expression)
    -> CallbackSite {
  CallbackSite site;
  clang::DynTypedNode node = clang::DynTypedNode::create(expression);
  while (true) {
    const auto parents = context.getParents(node);
    if (parents.empty()) {
      return site;
    }

    const clang::DynTypedNode& parent = parents[0];
    if (!site.inline_use) {
      const auto* assignment = parent.get<clang::BinaryOperator>();
      const bool assigned = assignment != nullptr && assignment->isAssignmentOp();
      if (parent.get<clang::VarDecl>() != nullptr || assigned) {
        return site;
      }

      const auto* call = parent.get<clang::CallExpr>();
      const clang::FunctionDecl* function = call == nullptr ? nullptr : call->getDirectCallee();
      const bool implicit = function != nullptr && function->isImplicit();
      if (call != nullptr && !implicit) {
        site.inline_use = true;

        const auto* method = llvm::dyn_cast_or_null<clang::CXXMethodDecl>(function);
        const bool member_operator =
            llvm::isa<clang::CXXOperatorCallExpr>(call) && method != nullptr && !method->isStatic();
        site.name = parameter_name(
            *call, function, expression, context.getSourceManager(), member_operator ? 1 : 0);
      } else if (const auto* constructor = parent.get<clang::CXXConstructExpr>()) {
        site.inline_use = true;
        site.name = parameter_name(
            *constructor, constructor->getConstructor(), expression, context.getSourceManager());
      } else if (parent.get<clang::ReturnStmt>() != nullptr) {
        site.inline_use = true;
      }
    }

    const auto* assertion = parent.get<clang::StaticAssertDecl>();
    if (site.inline_use && assertion != nullptr) {
      const clang::DeclContext* owner = assertion->getDeclContext();
      if (owner->isTranslationUnit() || owner->isNamespace()) {

        // Namespace assertions require constexpr callbacks because they have
        // no statement scope for an ordinary local declaration.
        site.statement = assertion->getBeginLoc();
        site.constant = true;
        return site;
      }
    }

    const auto* scope = parent.get<clang::CompoundStmt>();
    if (scope != nullptr) {
      const auto* statement = node.get<clang::Stmt>();
      const bool direct = statement != nullptr && (llvm::isa<clang::Expr>(statement) ||
                                                   llvm::isa<clang::ReturnStmt>(statement) ||
                                                   llvm::isa<clang::DeclStmt>(statement));
      if (site.inline_use && direct) {
        site.statement = statement->getBeginLoc();

        const clang::Stmt* previous = nullptr;
        for (const clang::Stmt* sibling : scope->body()) {
          if (sibling == statement) {
            site.break_before = previous != nullptr && !llvm::isa<clang::DeclStmt>(previous);
            break;
          }

          previous = sibling;
        }
      }

      return site;
    }

    node = parent;
  }
}

auto Callbacks::run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void {
  const auto* expression = match.Nodes.getNodeAs<clang::LambdaExpr>("callback");
  if (expression != nullptr) {
    expressions.push_back(expression);
  }
}

auto Callbacks::collect(
    const std::string& path,
    const std::string& source,
    clang::ASTContext& context,
    clang::tooling::Replacements& replacements,
    Report& report) const -> void {
  const clang::SourceManager& sources = context.getSourceManager();
  const clang::LangOptions& language = context.getLangOpts();
  std::map<std::pair<unsigned, unsigned>, CallbackSite> sites;
  for (const clang::LambdaExpr* expression : expressions) {
    const auto key = std::make_pair(
        expression->getBeginLoc().getRawEncoding(), expression->getEndLoc().getRawEncoding());
    const CallbackSite site = callback_site(context, *expression);
    const auto inserted = sites.emplace(key, site);
    if (!inserted.second) {
      CallbackSite& existing = inserted.first->second;
      const bool resolved = existing.name == "callback" && site.name != "callback";
      const bool scoped = existing.statement.isInvalid() && site.statement.isValid();
      if (resolved || scoped) {
        existing = site;
      }
    }
  }

  auto ordered = expressions;
  const auto inner_first = [&](const auto* left, const auto* right) -> bool {
    return sources.isBeforeInTranslationUnit(right->getBeginLoc(), left->getBeginLoc());
  };

  std::stable_sort(ordered.begin(), ordered.end(), inner_first);

  // Edits inside a moved lambda travel with its text. Processing inner lambdas
  // first preserves nested rewrites without parsing the generated source.
  std::vector<clang::tooling::Replacement> edits(replacements.begin(), replacements.end());
  std::set<std::pair<unsigned, unsigned>> extracted;
  for (const clang::LambdaExpr* expression : ordered) {
    const CallbackSite& site = sites.at(
        std::make_pair(
            expression->getBeginLoc().getRawEncoding(), expression->getEndLoc().getRawEncoding()));
    if (!site.inline_use) {
      continue;
    }

    const clang::SourceLocation opening = expression->getBeginLoc();
    const clang::SourceLocation closing = expression->getEndLoc();
    const clang::PresumedLoc location = sources.getPresumedLoc(opening);
    if (!location.isValid()) {
      continue;
    }

    const std::string diagnostic =
        std::string(location.getFilename()) + ":" + std::to_string(location.getLine());
    const bool macro = opening.isMacroID() || closing.isMacroID() || site.statement.isMacroID();
    if (macro || site.statement.isInvalid()) {
      report.add(diagnostic, "callback extraction needs a statement scope");
      continue;
    }

    const unsigned start = sources.getFileOffset(opening);
    const unsigned finish =
        sources.getFileOffset(clang::Lexer::getLocForEndOfToken(closing, 0, sources, language));
    const bool first = extracted.emplace(start, finish).second;
    if (!first) {
      continue;
    }

    std::string body = source.substr(start, finish - start);
    std::vector<clang::tooling::Replacement> retained;
    std::vector<clang::tooling::Replacement> nested;
    for (const clang::tooling::Replacement& edit : edits) {
      const bool inside =
          edit.getOffset() >= start && edit.getOffset() + edit.getLength() <= finish;
      (inside ? nested : retained).push_back(edit);
    }

    const auto descending = [](const auto& left, const auto& right) -> bool {
      return left.getOffset() > right.getOffset();
    };

    std::stable_sort(nested.begin(), nested.end(), descending);
    for (const clang::tooling::Replacement& edit : nested) {
      body.replace(edit.getOffset() - start, edit.getLength(), edit.getReplacementText());
    }

    retained.emplace_back(path, start, finish - start, site.name);
    retained.emplace_back(
        path, sources.getFileOffset(site.statement), 0,
        (site.break_before ? "\n\n" : "") +
            std::string(site.constant ? "constexpr auto " : "auto ") + site.name + " = " + body +
            ";\n\n");
    edits = std::move(retained);
  }

  clang::tooling::Replacements pending;
  std::map<unsigned, std::string> insertions;
  for (const clang::tooling::Replacement& edit : edits) {
    if (edit.getLength() == 0) {
      std::string& existing = insertions[edit.getOffset()];
      const std::string added = edit.getReplacementText().str();
      const bool whitespace = added.find_first_not_of(" \t\r\n") == std::string::npos;
      const bool empty = existing.find_first_not_of(" \t\r\n") == std::string::npos;
      if (!whitespace && empty) {
        existing += added;
      } else {
        existing = added + existing;
      }

      continue;
    }

    llvm::Error failure = pending.add(edit);
    if (failure) {
      report.add(path, "callback rewrite failed: " + llvm::toString(std::move(failure)));
      return;
    }
  }

  for (const auto& insertion : insertions) {
    llvm::Error failure =
        pending.add(clang::tooling::Replacement(path, insertion.first, 0, insertion.second));
    if (failure) {
      report.add(path, "callback rewrite failed: " + llvm::toString(std::move(failure)));
      return;
    }
  }

  replacements = std::move(pending);
}
