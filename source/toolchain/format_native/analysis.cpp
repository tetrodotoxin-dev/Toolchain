// # Toolchain
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/analysis.hpp"

#include "clang/AST/ASTConsumer.h"
#include "clang/AST/DeclCXX.h"
#include "clang/ASTMatchers/ASTMatchFinder.h"
#include "clang/Frontend/CompilerInstance.h"
#include "clang/Frontend/FrontendAction.h"
#include "clang/Tooling/Tooling.h"
#include "clang/Tooling/Transformer/MatchConsumer.h"
#include "clang/Tooling/Transformer/RewriteRule.h"
#include "clang/Tooling/Transformer/Transformer.h"
#include "llvm/Support/Casting.h"
#include "llvm/Support/Error.h"

#include <memory>
#include <string>
#include <utility>
#include <vector>

using namespace Toolchain::FormatNative;

static auto location_of(
    const clang::SourceManager& sources,
    clang::SourceLocation location) -> std::string {
  const clang::PresumedLoc presumed = sources.getPresumedLoc(location);
  if (!presumed.isValid()) {
    return "<unknown>";
  }

  return std::string(presumed.getFilename()) + ":" +
         std::to_string(presumed.getLine());
}

// Transformer metadata carries the matched source location through its change
// callback, including rules that intentionally make no source edit.
class FriendLocation
    : public clang::transformer::MatchComputation<std::string> {
 public:
  auto eval(
      const clang::ast_matchers::MatchFinder::MatchResult& match,
      std::string* output) const -> llvm::Error override {
    const auto* declaration =
        match.Nodes.getNodeAs<clang::FriendDecl>("friend");
    *output = location_of(*match.SourceManager, declaration->getLocation());
    return llvm::Error::success();
  }

  auto toString() const -> std::string override { return "friend location"; }
};

// HeaderRecords counts public class families in a source header.
// Specializations belong to their primary template, and nested helpers do not
// add a family.
class HeaderRecords : public clang::ast_matchers::MatchFinder::MatchCallback {
 public:
  auto run(const clang::ast_matchers::MatchFinder::MatchResult& match)
      -> void override {
    const auto* record = match.Nodes.getNodeAs<clang::CXXRecordDecl>("record");
    if (record == nullptr) {
      return;
    }

    const clang::DeclContext* owner = record->getDeclContext();
    const bool global = owner->isTranslationUnit();
    const bool namespaced = owner->isNamespace();
    if (global || namespaced) {
      const clang::Decl* identity = record->getCanonicalDecl();
      if (const auto* primary = record->getDescribedClassTemplate()) {
        identity = primary->getCanonicalDecl();
      } else if (
          const auto* specialization =
              llvm::dyn_cast<clang::ClassTemplateSpecializationDecl>(record)) {
        identity = specialization->getSpecializedTemplate()->getCanonicalDecl();
      }

      for (const clang::Decl* existing : declarations) {
        if (existing == identity) {
          return;
        }
      }

      declarations.push_back(identity);
    }
  }

  auto size() const -> std::size_t { return declarations.size(); }

 private:
  std::vector<const clang::Decl*> declarations;
};

class FriendFindings {
 public:
  FriendFindings(Report& destination) : report(destination) {}

  auto operator()(llvm::Expected<clang::tooling::TransformerResult<std::string>>
                      result) const -> void {
    if (!result) {
      report.add("<transformer>", llvm::toString(result.takeError()));
      return;
    }

    report.add(result->Metadata, "friend declaration is forbidden");
  }

 private:
  Report& report;
};

class AnalysisConsumer : public clang::ASTConsumer {
 public:
  AnalysisConsumer(Report& destination, std::string file, bool is_header)
      : report(destination),
        path(std::move(file)),
        friend_rule(
            clang::transformer::makeRule<std::string>(
                clang::ast_matchers::friendDecl(
                    clang::ast_matchers::isExpansionInMainFile())
                    .bind("friend"),
                clang::transformer::noopEdit(
                    clang::transformer::node("friend")),
                clang::transformer::Generator<std::string>(
                    std::make_shared<FriendLocation>())),
            FriendFindings(destination)),

        header(is_header) {
    friend_rule.registerMatchers(&finder);
    if (header) {
      finder.addMatcher(
          clang::ast_matchers::cxxRecordDecl(
              clang::ast_matchers::isDefinition(),
              clang::ast_matchers::isExpansionInMainFile(),
              clang::ast_matchers::unless(clang::ast_matchers::isImplicit()))
              .bind("record"),
          &records);
    }
  }

  auto HandleTranslationUnit(clang::ASTContext& context) -> void override {
    finder.matchAST(context);

    const std::size_t declarations = records.size();
    if (header && declarations != 1) {
      report.add(
          path, "header must define one top-level class or struct; found " +
                    std::to_string(declarations));
    }
  }

 private:
  Report& report;
  std::string path;
  HeaderRecords records;
  clang::tooling::Transformer friend_rule;
  clang::ast_matchers::MatchFinder finder;
  bool header;
};

class AnalysisAction : public clang::ASTFrontendAction {
 public:
  AnalysisAction(Report& destination, std::string file, bool is_header)
      : report(destination), path(std::move(file)), header(is_header) {}

  auto CreateASTConsumer(clang::CompilerInstance&, llvm::StringRef)
      -> std::unique_ptr<clang::ASTConsumer> override {
    return std::make_unique<AnalysisConsumer>(report, path, header);
  }

 private:
  Report& report;
  std::string path;
  bool header;
};

auto Analysis::run(
    const std::string& path,
    const std::string& source,
    const std::vector<std::string>& compiler_arguments,
    Report& report) -> bool {
  const bool header = path.ends_with(".hpp");
  return clang::tooling::runToolOnCodeWithArgs(
      std::make_unique<AnalysisAction>(report, path, header), source,
      compiler_arguments, path);
}
