// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/analysis.hpp"

#include "clang/Basic/DiagnosticOptions.h"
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
#include "toolchain/format_native/policy/headers.hpp"
#include "toolchain/format_native/policy/safety.hpp"
#include "toolchain/format_native/returns.hpp"
#include "toolchain/format_native/structure.hpp"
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

// Transformer metadata carries the matched source location through its change callback, including
// rules that intentionally make no source edit.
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
      clang::Preprocessor& processor,
      std::size_t& header_parse_ms)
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

        preprocessor(processor),
        header_parse_ms(header_parse_ms) {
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
    finder.addMatcher(
        clang::ast_matchers::namespaceDecl(clang::ast_matchers::isExpansionInMainFile())
            .bind("structure_namespace"),
        &structure);
    finder.addMatcher(
        clang::ast_matchers::usingDirectiveDecl(clang::ast_matchers::isExpansionInMainFile())
            .bind("structure_import"),
        &structure);
    finder.addMatcher(
        clang::ast_matchers::usingDecl(clang::ast_matchers::isExpansionInMainFile())
            .bind("structure_selection"),
        &structure);
    finder.addMatcher(
        clang::ast_matchers::namespaceAliasDecl(clang::ast_matchers::isExpansionInMainFile())
            .bind("structure_shortcut"),
        &structure);
    finder.addMatcher(
        clang::ast_matchers::tagDecl(clang::ast_matchers::isExpansionInMainFile())
            .bind("structure_record"),
        &structure);
    if (path.ends_with(".hpp")) {
      finder.addMatcher(
          clang::ast_matchers::functionDecl(
              clang::ast_matchers::isExpansionInMainFile(),
              clang::ast_matchers::unless(clang::ast_matchers::cxxMethodDecl()))
              .bind("structure_function"),
          &structure);
    }
  }

  auto HandleTranslationUnit(clang::ASTContext& context) -> void override {
    if (context.getDiagnostics().hasErrorOccurred()) {
      return;
    }

    const bool header = path.ends_with(".hpp") || path.ends_with(".h");
    if (header) {
      const auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(
          std::chrono::steady_clock::now() - parse_started);
      header_parse_ms = std::size_t(elapsed.count());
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

    structure.collect(path, context, preprocessor, report);
  }

 private:
  Report& report;
  clang::tooling::Replacements& replacements;
  const std::string& source;
  std::string path;
  Structure structure;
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
  clang::Preprocessor& preprocessor;
  std::size_t& header_parse_ms;
  const std::chrono::steady_clock::time_point parse_started = std::chrono::steady_clock::now();
};

class AnalysisAction : public clang::ASTFrontendAction {
 public:
  AnalysisAction(
      Report& destination,
      clang::tooling::Replacements& edits,
      const std::string& source,
      std::string file,
      std::size_t& header_parse_ms,
      bool quiet)
      : report(destination),
        replacements(edits),
        source(source),
        path(std::move(file)),
        header_parse_ms(header_parse_ms),
        quiet(quiet) {}

  auto BeginInvocation(clang::CompilerInstance& compiler) -> bool override {
    if (quiet) {
      // The base consumer counts diagnostics without printing. Those counts preserve the error
      // status of a failed parse when output is suppressed.
      auto consumer = std::make_unique<clang::DiagnosticConsumer>();
      compiler.getDiagnostics().setClient(consumer.release(), true);

      // ShowCarets also controls Clang's summary, so disable it for quiet reporting.
      compiler.getDiagnosticOpts().ShowCarets = false;
    }

    return true;
  }

  auto CreateASTConsumer(clang::CompilerInstance& compiler, llvm::StringRef)
      -> std::unique_ptr<clang::ASTConsumer> override {
    Memory::observe(compiler.getPreprocessor(), report);
    Structure::observe(compiler.getPreprocessor(), path, source, report);
    return std::make_unique<AnalysisConsumer>(
        report, replacements, source, path, compiler.getPreprocessor(), header_parse_ms);
  }

 private:
  Report& report;
  clang::tooling::Replacements& replacements;
  const std::string& source;
  std::string path;
  std::size_t& header_parse_ms;
  bool quiet;
};

auto Analysis::run(
    const std::string& path,
    const std::string& source,
    const std::vector<std::string>& compiler_arguments,
    std::string& rewritten,
    Report& report,
    std::size_t& header_parse_ms,
    bool quiet) -> bool {
  header_parse_ms = 0;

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
      std::make_unique<AnalysisAction>(report, replacements, source, path, header_parse_ms, quiet),
      source, overlay, compiler_arguments, path);
  const Policy::Tokens tokens(source);
  Policy::Safety::collect(path, tokens, report);
  Policy::Headers::collect(path, tokens, report);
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
