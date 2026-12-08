// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/analysis.hpp"

#include "toolchain/format_native/callbacks.hpp"
#include "toolchain/format_native/conditions.hpp"
#include "toolchain/format_native/directives.hpp"
#include "toolchain/format_native/forbidden.hpp"
#include "toolchain/format_native/paragraphs.hpp"
#include "toolchain/format_native/pch.hpp"
#include "toolchain/format_native/types.hpp"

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

// HeaderRecords counts top-level class families in a source header.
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
      const auto* primary = record->getDescribedClassTemplate();
      const auto* specialization =
          llvm::dyn_cast<clang::ClassTemplateSpecializationDecl>(record);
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

// LocalAliases expands function-local type names when the replacement preserves
// their meaning at every use. Declarator aliases need manual review.
class LocalAliases : public clang::ast_matchers::MatchFinder::MatchCallback {
 public:
  auto run(const clang::ast_matchers::MatchFinder::MatchResult& match)
      -> void override {
    const auto* alias =
        match.Nodes.getNodeAs<clang::TypeAliasDecl>("local_alias");
    if (alias != nullptr) {
      declarations.push_back(alias);
      return;
    }

    const auto* location = match.Nodes.getNodeAs<clang::TypeLoc>("alias_use");
    if (location == nullptr) {
      return;
    }

    const auto* type = location->getType()->getAs<clang::TypedefType>();
    if (type == nullptr) {
      return;
    }

    const auto* referenced =
        llvm::dyn_cast<clang::TypeAliasDecl>(type->getDecl());
    if (referenced != nullptr) {
      uses.push_back({referenced, location->getBeginLoc()});
    }
  }

  auto collect(
      const std::string& path,
      const std::string& source,
      const clang::ASTContext& context,
      clang::tooling::Replacements& replacements,
      Report& report) const -> void {
    const clang::SourceManager& sources = context.getSourceManager();
    const clang::LangOptions& language = context.getLangOpts();
    for (const clang::TypeAliasDecl* alias : declarations) {
      if (!alias->getDeclContext()->isFunctionOrMethod()) {
        continue;
      }

      const clang::QualType type = alias->getUnderlyingType();
      const bool plain =
          !type.isConstQualified() && !type.isVolatileQualified() &&
          !type->isPointerType() && !type->isReferenceType() &&
          !type->isArrayType() && !type->isFunctionType() &&
          !type->isMemberPointerType() && !type->isDependentType();
      const bool macro = alias->getBeginLoc().isMacroID();
      if (!plain || macro) {
        report.add(
            location_of(sources, alias->getLocation()),
            "alias requires manual review");
        continue;
      }

      const clang::TypeLoc target_location =
          alias->getTypeSourceInfo()->getTypeLoc();
      const clang::CharSourceRange target_range =
          clang::CharSourceRange::getTokenRange(
              target_location.getSourceRange());
      const llvm::StringRef target =
          clang::Lexer::getSourceText(target_range, sources, language);
      const bool qualified = target.starts_with("::");
      const bool builtin = type->isBuiltinType();
      const bool empty = target.empty();
      const bool commented = target.contains("/*") || target.contains("//");
      if (empty || commented) {
        report.add(
            location_of(sources, alias->getLocation()),
            "alias requires manual review");
        continue;
      }

      const std::string expanded =
          qualified || builtin
              ? target.str()
              : clang::TypeName::getFullyQualifiedName(
                    type, context, context.getPrintingPolicy(), true);
      if (expanded.empty()) {
        report.add(
            location_of(sources, alias->getLocation()),
            "alias requires manual review");
        continue;
      }

      const clang::SourceLocation end_location =
          clang::Lexer::getLocForEndOfToken(
              alias->getEndLoc(), 0, sources, language);
      if (end_location.isInvalid()) {
        continue;
      }

      const std::size_t start = sources.getFileOffset(alias->getBeginLoc());
      std::size_t finish = sources.getFileOffset(end_location);
      if (finish == 0 || source[finish - 1] != ';') {
        finish = source.find(';', finish);
        if (finish == std::string::npos) {
          continue;
        }

        ++finish;
      }

      const std::size_t line_end = source.find('\n', finish);
      const std::size_t tail =
          line_end == std::string::npos ? source.size() : line_end;
      const std::size_t following = source.find_first_not_of(" \t\r", finish);
      const bool trailing_comment =
          following < tail && (source.compare(following, 2, "//") == 0 ||
                               source.compare(following, 2, "/*") == 0);
      const bool block_comment = source.find("/*", start) < finish;
      const bool line_comment = source.find("//", start) < finish;
      if (trailing_comment || block_comment || line_comment) {
        continue;
      }

      bool safe = true;
      std::vector<clang::tooling::Replacement> edits;
      const std::string name = alias->getNameAsString();
      for (const auto& use : uses) {
        if (use.alias != alias) {
          continue;
        }

        if (use.location.isMacroID()) {
          safe = false;
          break;
        }

        const std::size_t offset = sources.getFileOffset(use.location);
        if (source.compare(offset, name.size(), name) != 0) {
          safe = false;
          break;
        }

        edits.emplace_back(path, offset, name.size(), expanded);
      }

      if (!safe) {
        report.add(
            location_of(sources, alias->getLocation()),
            "alias requires manual review");
        continue;
      }

      std::size_t remove_start = start;
      std::size_t remove_finish = finish;
      const std::size_t line_start = source.rfind('\n', start) + 1;
      const bool only_indent =
          source.find_first_not_of(" \t", line_start) == start;
      const bool alone = following >= tail;
      if (only_indent && alone) {
        remove_start = line_start;
        remove_finish = tail < source.size() ? tail + 1 : tail;
      }

      edits.emplace_back(path, remove_start, remove_finish - remove_start, "");

      clang::tooling::Replacements pending = replacements;
      bool complete = true;
      for (const clang::tooling::Replacement& edit : edits) {
        llvm::Error failure = pending.add(edit);
        if (failure) {
          report.add(
              location_of(sources, alias->getLocation()),
              "alias rewrite failed: " + llvm::toString(std::move(failure)));
          complete = false;
          break;
        }
      }

      if (complete) {
        replacements = std::move(pending);
      }
    }
  }

 private:
  struct Use {
    const clang::TypeAliasDecl* alias;
    clang::SourceLocation location;
  };

  std::vector<const clang::TypeAliasDecl*> declarations;
  std::vector<Use> uses;
};

// ScalarInitializers rewrites one-value list initialization. A scalar has no
// initializer-list constructor whose selection could change with parentheses.
class ScalarInitializers
    : public clang::ast_matchers::MatchFinder::MatchCallback {
 public:
  auto run(const clang::ast_matchers::MatchFinder::MatchResult& match)
      -> void override {
    const auto* declaration =
        match.Nodes.getNodeAs<clang::VarDecl>("scalar_initializer");
    if (declaration != nullptr) {
      variables.push_back(declaration);
    }
  }

  auto collect(
      const std::string& path,
      const clang::ASTContext& context,
      clang::tooling::Replacements& replacements,
      Report& report) const -> void {
    const clang::SourceManager& sources = context.getSourceManager();
    for (const clang::VarDecl* variable : variables) {
      const bool list = variable->getInitStyle() == clang::VarDecl::ListInit;
      const bool builtin =
          variable->getType().getCanonicalType()->isBuiltinType();
      const bool array = variable->getType()->isArrayType();
      const bool placeholder = variable->getType()->isPlaceholderType();
      if (!list || !builtin || array || placeholder) {
        continue;
      }

      const auto* initializer =
          llvm::dyn_cast_or_null<clang::InitListExpr>(variable->getInit());
      if (initializer == nullptr) {
        continue;
      }

      if (initializer->getNumInits() != 1) {
        continue;
      }

      const clang::SourceLocation opening = initializer->getLBraceLoc();
      const clang::SourceLocation closing = initializer->getRBraceLoc();
      const bool macro_opening = opening.isMacroID();
      const bool macro_closing = closing.isMacroID();
      if (macro_opening || macro_closing) {
        continue;
      }

      const unsigned start = sources.getFileOffset(opening);
      const unsigned finish = sources.getFileOffset(closing);
      clang::tooling::Replacements pending = replacements;
      llvm::Error first =
          pending.add(clang::tooling::Replacement(path, start, 1, "("));
      if (first) {
        report.add(
            location_of(sources, opening),
            "initializer rewrite failed: " + llvm::toString(std::move(first)));
        continue;
      }

      llvm::Error second =
          pending.add(clang::tooling::Replacement(path, finish, 1, ")"));
      if (second) {
        report.add(
            location_of(sources, closing),
            "initializer rewrite failed: " + llvm::toString(std::move(second)));
        continue;
      }

      replacements = std::move(pending);
    }
  }

 private:
  std::vector<const clang::VarDecl*> variables;
};

class AnalysisConsumer : public clang::ASTConsumer {
 public:
  AnalysisConsumer(
      Report& destination,
      clang::tooling::Replacements& edits,
      const std::string& source,
      std::string file,
      bool is_header,
      clang::Preprocessor& processor)
      : report(destination),
        replacements(edits),
        source(source),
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

        header(is_header),
        preprocessor(processor) {
    friend_rule.registerMatchers(&finder);
    finder.addMatcher(
        clang::ast_matchers::typeAliasDecl(
            clang::ast_matchers::isExpansionInMainFile())
            .bind("local_alias"),
        &aliases);
    finder.addMatcher(
        clang::ast_matchers::typeLoc(
            clang::ast_matchers::loc(clang::ast_matchers::typedefType()),
            clang::ast_matchers::isExpansionInMainFile())
            .bind("alias_use"),
        &aliases);
    finder.addMatcher(
        clang::ast_matchers::varDecl(
            clang::ast_matchers::isExpansionInMainFile())
            .bind("scalar_initializer"),
        &initializers);
    finder.addMatcher(
        clang::ast_matchers::ifStmt(
            clang::ast_matchers::isExpansionInMainFile())
            .bind("condition"),
        &conditions);
    finder.addMatcher(
        clang::ast_matchers::compoundStmt(
            clang::ast_matchers::isExpansionInMainFile())
            .bind("paragraph"),
        &paragraphs);
    finder.addMatcher(
        clang::ast_matchers::lambdaExpr(
            clang::ast_matchers::isExpansionInMainFile())
            .bind("callback"),
        &callbacks);
    finder.addMatcher(
        clang::ast_matchers::typeLoc(
            clang::ast_matchers::isExpansionInMainFile())
            .bind("forbidden_type"),
        &forbidden);
    finder.addMatcher(
        clang::ast_matchers::callExpr(
            clang::ast_matchers::isExpansionInMainFile())
            .bind("forbidden_call"),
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
                "U8", "U16", "U32", "U64", "S8", "S16", "S32", "S64", "R32",
                "R64"))
            .bind("project_integer"),
        &types);
    finder.addMatcher(
        clang::ast_matchers::typedefNameDecl(
            clang::ast_matchers::isExpansionInMainFile())
            .bind("alias_definition"),
        &types);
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
    aliases.collect(path, source, context, replacements, report);
    initializers.collect(path, context, replacements, report);
    conditions.collect(context, report);
    forbidden.collect(context, report);
    types.collect(path, source, context, replacements, report);
    paragraphs.collect(path, source, context, replacements, report);
    Directives::collect(path, source, context, replacements, report);
    callbacks.collect(path, source, context, replacements, report);

    const std::size_t declarations = records.size();
    bool private_header = false;
    if (header) {
      clang::IdentifierInfo* marker =
          preprocessor.getIdentifierInfo("TOOLCHAIN_PRIVATE_HEADER");
      const clang::MacroDefinition definition =
          preprocessor.getMacroDefinition(marker);
      const clang::MacroInfo* macro = definition.getMacroInfo();
      private_header =
          macro != nullptr && context.getSourceManager().isWrittenInMainFile(
                                  macro->getDefinitionLoc());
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
  LocalAliases aliases;
  ScalarInitializers initializers;
  Conditions conditions;
  Callbacks callbacks;
  Forbidden forbidden;
  Types types;
  Paragraphs paragraphs;
  clang::tooling::Transformer friend_rule;
  clang::ast_matchers::MatchFinder finder;
  bool header;
  clang::Preprocessor& preprocessor;
};

class AnalysisAction : public clang::ASTFrontendAction {
 public:
  AnalysisAction(
      Report& destination,
      clang::tooling::Replacements& edits,
      const std::string& source,
      std::string file,
      bool is_header)
      : report(destination),
        replacements(edits),
        source(source),
        path(std::move(file)),
        header(is_header) {}

  auto CreateASTConsumer(clang::CompilerInstance& compiler, llvm::StringRef)
      -> std::unique_ptr<clang::ASTConsumer> override {
    return std::make_unique<AnalysisConsumer>(
        report, replacements, source, path, header, compiler.getPreprocessor());
  }

 private:
  Report& report;
  clang::tooling::Replacements& replacements;
  const std::string& source;
  std::string path;
  bool header;
};

auto Analysis::run(
    const std::string& path,
    const std::string& source,
    const std::vector<std::string>& compiler_arguments,
    std::string& rewritten,
    Report& report) -> bool {
  const bool header = path.ends_with(".hpp");
  clang::tooling::Replacements replacements;
  const bool parsed = clang::tooling::runToolOnCodeWithArgs(
      std::make_unique<AnalysisAction>(
          report, replacements, source, path, header),
      source, compiler_arguments, path);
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
