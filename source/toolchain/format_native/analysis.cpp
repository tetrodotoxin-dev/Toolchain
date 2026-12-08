// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/analysis.hpp"

#include "llvm/Support/MemoryBuffer.h"
#include "llvm/Support/VirtualFileSystem.h"
#include "toolchain/format_native/aliases.hpp"
#include "toolchain/format_native/callbacks.hpp"
#include "toolchain/format_native/conditions.hpp"
#include "toolchain/format_native/directives.hpp"
#include "toolchain/format_native/forbidden.hpp"
#include "toolchain/format_native/initializers.hpp"
#include "toolchain/format_native/memory.hpp"
#include "toolchain/format_native/paragraphs.hpp"
#include "toolchain/format_native/pch.hpp"
#include "toolchain/format_native/returns.hpp"
#include "toolchain/format_native/types.hpp"

#include <chrono>
#include <memory>
#include <string>
#include <utility>
#include <vector>

using namespace Toolchain::FormatNative;

static auto location_of(const clang::SourceManager& sources, clang::SourceLocation location)
    -> std::string {
  const clang::PresumedLoc presumed = sources.getPresumedLoc(location);
  if (!presumed.isValid()) {
    return "<unknown>";
  }

  return std::string(presumed.getFilename()) + ":" + std::to_string(presumed.getLine());
}

// Transformer metadata carries the matched source location through its change
// callback, including rules that intentionally make no source edit.
class FriendLocation : public clang::transformer::MatchComputation<std::string> {
 public:
  auto eval(const clang::ast_matchers::MatchFinder::MatchResult& match, std::string* output) const
      -> llvm::Error override {
    const auto* declaration = match.Nodes.getNodeAs<clang::FriendDecl>("friend");
    *output = location_of(*match.SourceManager, declaration->getLocation());
    return llvm::Error::success();
  }

  auto toString() const -> std::string override { return "friend location"; }
};

// HeaderRecords applies the one class per header rule to template families.
// A specialization belongs to its primary template even when Clang creates a
// separate record for it. Nested classes belong to the enclosing definition.
class HeaderRecords : public clang::ast_matchers::MatchFinder::MatchCallback {
 public:
  auto run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void override {
    const auto* record = match.Nodes.getNodeAs<clang::CXXRecordDecl>("record");
    if (record == nullptr) {
      return;
    }

    const clang::DeclContext* owner = record->getDeclContext();
    const bool global = owner->isTranslationUnit();
    const bool namespaced = owner->isNamespace();
    if (global || namespaced) {
      const clang::Decl* identity = record->getCanonicalDecl();
      const auto* primary = record->getDescribedClassTemplate();
      const auto* specialization = llvm::dyn_cast<clang::ClassTemplateSpecializationDecl>(record);
      if (primary != nullptr) {
        identity = primary->getCanonicalDecl();
      } else if (specialization != nullptr) {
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

  auto operator()(llvm::Expected<clang::tooling::TransformerResult<std::string>> result) const
      -> void {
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
  AnalysisConsumer(
      Report& destination,
      clang::tooling::Replacements& edits,
      const std::string& source,
      std::string file,
      bool is_header,
      clang::Preprocessor& processor,
      unsigned header_budget_ms)
      : report(destination),
        replacements(edits),
        source(source),
        path(std::move(file)),
        friend_rule(
            clang::transformer::makeRule<std::string>(
                clang::ast_matchers::friendDecl(clang::ast_matchers::isExpansionInMainFile())
                    .bind("friend"),
                clang::transformer::noopEdit(clang::transformer::node("friend")),
                clang::transformer::Generator<std::string>(std::make_shared<FriendLocation>())),
            FriendFindings(destination)),

        header(is_header),
        preprocessor(processor),
        header_budget_ms(header_budget_ms) {
    friend_rule.registerMatchers(&finder);
    finder.addMatcher(
        clang::ast_matchers::typedefNameDecl(clang::ast_matchers::isExpansionInMainFile())
            .bind("alias_declaration"),
        &aliases);
    finder.addMatcher(
        clang::ast_matchers::typeLoc(clang::ast_matchers::isExpansionInMainFile())
            .bind("alias_use"),
        &aliases);
    finder.addMatcher(
        clang::ast_matchers::varDecl(clang::ast_matchers::isExpansionInMainFile())
            .bind("object_initializer"),
        &initializers);
    finder.addMatcher(
        clang::ast_matchers::fieldDecl(clang::ast_matchers::isExpansionInMainFile())
            .bind("field_initializer"),
        &initializers);
    finder.addMatcher(
        clang::ast_matchers::cxxConstructorDecl(clang::ast_matchers::isExpansionInMainFile())
            .bind("constructor_initializer"),
        &initializers);
    finder.addMatcher(
        clang::ast_matchers::ifStmt(clang::ast_matchers::isExpansionInMainFile()).bind("condition"),
        &conditions);
    finder.addMatcher(
        clang::ast_matchers::compoundStmt(clang::ast_matchers::isExpansionInMainFile())
            .bind("paragraph"),
        &paragraphs);
    finder.addMatcher(
        clang::ast_matchers::lambdaExpr(clang::ast_matchers::isExpansionInMainFile())
            .bind("callback"),
        &callbacks);
    finder.addMatcher(
        clang::ast_matchers::typeLoc(clang::ast_matchers::isExpansionInMainFile())
            .bind("forbidden_type"),
        &forbidden);
    finder.addMatcher(
        clang::ast_matchers::callExpr(clang::ast_matchers::isExpansionInMainFile())
            .bind("forbidden_call"),
        &forbidden);
    finder.addMatcher(
        clang::ast_matchers::stringLiteral(clang::ast_matchers::isExpansionInMainFile())
            .bind("forbidden_string"),
        &forbidden);
    finder.addMatcher(
        clang::ast_matchers::characterLiteral(clang::ast_matchers::isExpansionInMainFile())
            .bind("forbidden_character"),
        &forbidden);
    finder.addMatcher(
        clang::ast_matchers::fieldDecl(clang::ast_matchers::isExpansionInMainFile())
            .bind("forbidden_field"),
        &forbidden);
    finder.addMatcher(
        clang::ast_matchers::lambdaExpr(clang::ast_matchers::isExpansionInMainFile())
            .bind("forbidden_lambda"),
        &forbidden);
    finder.addMatcher(
        clang::ast_matchers::tagDecl(clang::ast_matchers::isExpansionInMainFile())
            .bind("forbidden_forward"),
        &forbidden);
    finder.addMatcher(
        clang::ast_matchers::typeLoc(
            clang::ast_matchers::loc(clang::ast_matchers::typedefType()),
            clang::ast_matchers::isExpansionInMainFile())
            .bind("integer_use"),
        &types);
    finder.addMatcher(
        clang::ast_matchers::typeLoc(
            clang::ast_matchers::loc(clang::ast_matchers::builtinType()),
            clang::ast_matchers::isExpansionInMainFile())
            .bind("integer_use"),
        &types);
    finder.addMatcher(
        clang::ast_matchers::typedefNameDecl(
            clang::ast_matchers::hasAnyName(
                "U8", "U16", "U32", "U64", "S8", "S16", "S32", "S64", "R32", "R64"))
            .bind("project_integer"),
        &types);
    finder.addMatcher(
        clang::ast_matchers::typedefNameDecl(clang::ast_matchers::isExpansionInMainFile())
            .bind("alias_definition"),
        &types);
    finder.addMatcher(
        clang::ast_matchers::declRefExpr(clang::ast_matchers::isExpansionInMainFile())
            .bind("memory_reference"),
        &memory);
    finder.addMatcher(
        clang::ast_matchers::declRefExpr(clang::ast_matchers::isExpansionInMainFile())
            .bind("forbidden_reference"),
        &forbidden);
    finder.addMatcher(
        clang::ast_matchers::expr(
            clang::ast_matchers::anyOf(
                clang::ast_matchers::cxxNewExpr(), clang::ast_matchers::cxxDeleteExpr()),
            clang::ast_matchers::isExpansionInMainFile())
            .bind("memory_allocation"),
        &memory);
    finder.addMatcher(
        clang::ast_matchers::functionDecl(clang::ast_matchers::isExpansionInMainFile())
            .bind("function_return"),
        &returns);
    if (header) {
      finder.addMatcher(
          clang::ast_matchers::cxxRecordDecl(
              clang::ast_matchers::isDefinition(), clang::ast_matchers::isExpansionInMainFile(),
              clang::ast_matchers::unless(clang::ast_matchers::isImplicit()))
              .bind("record"),
          &records);
    }
  }

  auto HandleTranslationUnit(clang::ASTContext& context) -> void override {
    if (context.getDiagnostics().hasErrorOccurred()) {
      return;
    }

    if (path.ends_with(".hpp") || path.ends_with(".h")) {
      const auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(
          std::chrono::steady_clock::now() - parse_started);
      if (elapsed.count() > header_budget_ms) {
        report.add(
            path, "header parsing took " + std::to_string(elapsed.count()) + " ms, exceeding the " +
                      std::to_string(header_budget_ms) +
                      " ms budget; this includes transitive headers");
      }
    }

    finder.matchAST(context);
    aliases.collect(path, source, context, replacements, report);
    conditions.collect(context, report);
    forbidden.collect(context, report);
    memory.collect(path, context, report);
    types.collect(path, source, context, replacements, report);
    initializers.collect(path, source, context, replacements, report);
    returns.collect(path, source, context, replacements, report);
    paragraphs.collect(path, source, context, replacements, report);
    Directives::collect(path, source, context, replacements, report);
    callbacks.collect(path, source, context, replacements, report);

    const std::size_t declarations = records.size();
    bool private_header = false;
    if (header) {
      clang::IdentifierInfo* marker = preprocessor.getIdentifierInfo("TOOLCHAIN_PRIVATE_HEADER");
      const clang::MacroDefinition definition = preprocessor.getMacroDefinition(marker);
      const clang::MacroInfo* macro = definition.getMacroInfo();
      private_header = macro != nullptr &&
                       context.getSourceManager().isWrittenInMainFile(macro->getDefinitionLoc());
    }

    if (header && !private_header && declarations != 1) {
      report.add(
          path, "header must define one top-level class or struct; found " +
                    std::to_string(declarations));
    }
  }

 private:
  Report& report;
  clang::tooling::Replacements& replacements;
  const std::string& source;
  std::string path;
  HeaderRecords records;
  Aliases aliases;
  Initializers initializers;
  Conditions conditions;
  Callbacks callbacks;
  Forbidden forbidden;
  Memory memory;
  Types types;
  Returns returns;
  Paragraphs paragraphs;
  clang::tooling::Transformer friend_rule;
  clang::ast_matchers::MatchFinder finder;
  bool header;
  clang::Preprocessor& preprocessor;
  unsigned header_budget_ms;
  const std::chrono::steady_clock::time_point parse_started = std::chrono::steady_clock::now();
};

class AnalysisAction : public clang::ASTFrontendAction {
 public:
  AnalysisAction(
      Report& destination,
      clang::tooling::Replacements& edits,
      const std::string& source,
      std::string file,
      bool is_header,
      unsigned header_budget_ms)
      : report(destination),
        replacements(edits),
        source(source),
        path(std::move(file)),
        header(is_header),
        header_budget_ms(header_budget_ms) {}

  auto CreateASTConsumer(clang::CompilerInstance& compiler, llvm::StringRef)
      -> std::unique_ptr<clang::ASTConsumer> override {
    Memory::observe(compiler.getPreprocessor(), report);
    return std::make_unique<AnalysisConsumer>(
        report, replacements, source, path, header, compiler.getPreprocessor(), header_budget_ms);
  }

 private:
  Report& report;
  clang::tooling::Replacements& replacements;
  const std::string& source;
  std::string path;
  bool header;
  unsigned header_budget_ms;
};

auto Analysis::run(
    const std::string& path,
    const std::string& source,
    const std::vector<std::string>& compiler_arguments,
    std::string& rewritten,
    Report& report,
    unsigned header_budget_ms) -> bool {
  const bool header = path.ends_with(".hpp");
  clang::tooling::Replacements replacements;
  llvm::IntrusiveRefCntPtr<llvm::vfs::FileSystem> files(
      llvm::vfs::createPhysicalFileSystem().release());
  for (const std::string& argument : compiler_arguments) {
    const llvm::StringRef value(argument);
    if (value.starts_with("-working-directory=")) {
      const auto failure = files->setCurrentWorkingDirectory(value.drop_front(19));
      if (failure) {
        report.add(path, "compiler directory is unavailable: " + failure.message());
        return false;
      }
    }
  }

  auto input = llvm::makeIntrusiveRefCnt<llvm::vfs::InMemoryFileSystem>();
  input->addFile(path, 0, llvm::MemoryBuffer::getMemBufferCopy(source, path));
  auto overlay = llvm::makeIntrusiveRefCnt<llvm::vfs::OverlayFileSystem>(files);
  overlay->pushOverlay(input);
  const bool parsed = clang::tooling::runToolOnCodeWithArgs(
      std::make_unique<AnalysisAction>(
          report, replacements, source, path, header, header_budget_ms),
      source, overlay, compiler_arguments, path);
  if (!parsed) {
    return false;
  }

  auto output = clang::tooling::applyAllReplacements(source, replacements);
  if (!output) {
    report.add(path, "rewrites failed: " + llvm::toString(output.takeError()));
    return false;
  }

  rewritten = std::move(*output);
  return true;
}
