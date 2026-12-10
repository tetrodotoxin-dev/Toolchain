// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/paragraphs.hpp"

#include <set>
#include <string>
#include <utility>
#include <vector>

using namespace Toolchain::FormatNative;

static auto blank_before(const std::string& source, unsigned offset) -> bool {
  unsigned lines = 0;
  while (offset != 0) {
    const char character = source[--offset];
    if (character == '\n') {
      ++lines;
    } else if (character != ' ' && character != '\t' && character != '\r') {
      break;
    }
  }

  return lines >= 2;
}

static auto rank_of(const clang::Stmt& statement) -> int {
  if (llvm::isa<clang::DeclStmt>(statement)) {
    return 0;
  }

  if (llvm::isa<
          clang::IfStmt, clang::ForStmt, clang::CXXForRangeStmt, clang::WhileStmt, clang::DoStmt,
          clang::SwitchStmt, clang::CXXTryStmt, clang::CompoundStmt>(statement)) {
    return 2;
  }

  return 1;
}

static auto lexical_breaks(
    const std::string& source,
    const clang::ASTContext& context,
    const std::set<unsigned>& block_endings,
    std::set<unsigned>& boundaries,
    std::vector<clang::tooling::Replacement>& edits) -> void {
  const clang::SourceManager& sources = context.getSourceManager();
  const clang::SourceLocation start = sources.getLocForStartOfFile(sources.getMainFileID());
  clang::Lexer lexer(
      start, context.getLangOpts(), source.data(), source.data(), source.data() + source.size());
  lexer.SetCommentRetentionState(true);

  bool directive = false;
  bool braced = false;
  bool complete = false;
  bool comment_group = false;
  bool after_opening = false;
  unsigned previous_end = 0;
  while (true) {
    clang::Token token;
    lexer.LexFromRawLexer(token);
    if (token.is(clang::tok::eof)) {
      break;
    }

    const unsigned offset = sources.getFileOffset(token.getLocation());
    if (token.isAtStartOfLine()) {
      directive = token.is(clang::tok::hash);
    }

    if (directive) {
      braced = false;
      complete = false;
      comment_group = false;
      after_opening = false;
      continue;
    }

    const llvm::StringRef spelling(source.data() + offset, token.getLength());
    const bool continuation = spelling == "else" || spelling == "catch" || spelling == "while";
    const bool closing = token.is(clang::tok::r_brace);
    const bool semicolon = token.is(clang::tok::semi);
    const bool comment = token.is(clang::tok::comment);
    const bool trailing = comment && source.find('\n', previous_end) >= offset;
    if (braced && semicolon) {
      complete = true;
    } else if (braced && !trailing) {
      const bool attached = token.isOneOf(
          clang::tok::l_paren, clang::tok::r_paren, clang::tok::r_square, clang::tok::comma,
          clang::tok::coloncolon, clang::tok::period, clang::tok::arrow);
      if (complete && !closing && !continuation && !attached) {
        boundaries.insert(offset);
      }

      braced = false;
    }

    if (comment) {
      const std::size_t newline = source.rfind('\n', offset);
      const std::size_t line = newline == std::string::npos ? 0 : newline + 1;
      const bool standalone = source.find_first_not_of(" \t\r", line) == offset;
      if (standalone && !comment_group && !after_opening && offset != 0) {
        boundaries.insert(offset);
      }

      comment_group = standalone || after_opening;
    } else {
      if (comment_group && boundaries.contains(offset)) {
        // AST locations point to the macro call. A leading comment starts its
        // paragraph, so the call follows without another blank line.
        boundaries.erase(offset);
        if (blank_before(source, offset)) {
          const auto last = source.rfind('\n', offset);
          edits.emplace_back(
              sources, start.getLocWithOffset(int(previous_end)), unsigned(last) - previous_end,
              "");
        }
      }

      comment_group = false;
    }

    if (closing) {
      braced = true;
      complete = block_endings.contains(offset);
    }

    previous_end = offset + token.getLength();
    after_opening = token.is(clang::tok::l_brace);
  }
}

auto Paragraphs::run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void {
  const auto* scope = match.Nodes.getNodeAs<clang::CompoundStmt>("paragraph");
  if (scope != nullptr) {
    scopes.push_back(scope);
  }
}

auto Paragraphs::collect(
    const std::string& path,
    const std::string& source,
    const clang::ASTContext& context,
    clang::tooling::Replacements& replacements,
    Report& report) const -> void {
  const clang::SourceManager& sources = context.getSourceManager();
  std::set<unsigned> boundaries;
  std::set<unsigned> block_endings;
  for (const clang::CompoundStmt* scope : scopes) {
    if (scope->getLBracLoc().isMacroID()) {
      continue;
    }

    block_endings.insert(sources.getFileOffset(scope->getRBracLoc()));

    int state = -1;
    unsigned previous_end = sources.getFileOffset(scope->getLBracLoc()) + 1;
    for (const clang::Stmt* statement : scope->body()) {
      const clang::SourceLocation location = statement->getBeginLoc();
      if (location.isInvalid() || statement->getEndLoc().isInvalid() || location.isMacroID() ||
          statement->getEndLoc().isMacroID()) {
        if (state == 2 && location.isMacroID()) {
          const auto invocation = sources.getExpansionLoc(location);
          if (sources.isWrittenInMainFile(invocation)) {
            boundaries.insert(sources.getFileOffset(invocation));
          }
        }

        state = -1;
        continue;
      }

      const unsigned offset = sources.getFileOffset(location);
      const std::string gap = source.substr(previous_end, offset - previous_end);
      const bool comment =
          gap.find("//") != std::string::npos || gap.find("/*") != std::string::npos;
      const bool blank = blank_before(source, offset);
      if (blank || comment) {
        state = -1;
      }

      const int rank = rank_of(*statement);
      if (state == 2 || rank < state) {
        boundaries.insert(offset);
      }

      state = rank;
      previous_end = sources.getFileOffset(
          clang::Lexer::getLocForEndOfToken(
              statement->getEndLoc(), 0, sources, context.getLangOpts()));
    }
  }

  std::vector<clang::tooling::Replacement> edits;
  lexical_breaks(source, context, block_endings, boundaries, edits);
  for (const unsigned offset : boundaries) {
    if (blank_before(source, offset)) {
      continue;
    }

    edits.emplace_back(path, offset, 0, "\n\n");
  }

  for (const auto& edit : edits) {
    llvm::Error failure = replacements.add(edit);
    if (failure) {
      report.add(path, "paragraph rewrite failed: " + llvm::toString(std::move(failure)));
    }
  }
}
