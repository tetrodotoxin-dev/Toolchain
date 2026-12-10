// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/comments/scan.hpp"

#include "clang/Basic/LangOptions.h"
#include "clang/Lex/Lexer.h"
#include "llvm/Support/MemoryBuffer.h"
#include "toolchain/format_native/comments/pattern.hpp"
#include "toolchain/format_native/comments/text.hpp"

#include <algorithm>

using namespace Toolchain::FormatNative;

struct CommentBlock {
  std::size_t first;
  std::size_t last;
  bool line;
};

static auto comment_line(std::string_view line) -> bool {
  line = Comments::Text::trim(line);
  if (line.starts_with("//")) {
    return true;
  }

  return line.starts_with('#') &&
         !Comments::Pattern::has(
             R"(^#\s*(?:define|elif|elifdef|elifndef|else|endif|error|if|ifdef|ifndef|)"
             R"(include|pragma|undef)\b)",
             line, false);
}

static auto extent(
    const std::vector<std::string_view>& lines,
    const std::vector<std::string_view>& code,
    std::size_t first) -> std::size_t {
  std::size_t ordinary = first;
  while (ordinary < lines.size() && ordinary - first < 16) {
    const auto current = Comments::Text::trim(lines[ordinary]);
    const bool comment = comment_line(current);
    if (current.empty() || comment || current.starts_with("/*")) {
      break;
    }

    ++ordinary;
  }

  std::string prelude;
  for (std::size_t index = first; index < std::min(first + 8, code.size()); ++index) {
    prelude.append(code[index]);
    prelude += '\n';
  }

  if (!Comments::Pattern::has(R"(\b(?:class|struct)\s+[A-Za-z_][A-Za-z0-9_]*\b)", prelude, false)) {
    return ordinary;
  }

  int depth = 0;
  bool opened = false;
  for (std::size_t index = first; index < code.size(); ++index) {
    for (const char character : code[index]) {
      if (character == '{') {
        ++depth;
        opened = true;
      } else if (character == '}' && opened) {
        --depth;
      }
    }

    if (opened && depth == 0) {
      return index + 1;
    }
  }

  return ordinary;
}

auto Comments::Scan::collect(std::string_view path, std::string_view source) -> Result {
  Result result;
  result.code = source;

  const auto buffer =
      llvm::MemoryBuffer::getMemBufferCopy(llvm::StringRef(source.data(), source.size()));
  clang::LangOptions language;
  language.CPlusPlus = true;
  language.CPlusPlus11 = true;
  language.CPlusPlus20 = true;
  language.CPlusPlus23 = true;
  language.LineComment = true;

  // Raw lexing needs only an offset origin, so comment extraction never opens
  // the source's include tree.
  const auto origin = clang::SourceLocation::getFromRawEncoding(1);
  clang::Lexer lexer(
      origin, language, buffer->getBufferStart(), buffer->getBufferStart(), buffer->getBufferEnd());
  lexer.SetCommentRetentionState(true);

  std::vector<CommentBlock> blocks;
  while (true) {
    clang::Token token;
    lexer.LexFromRawLexer(token);
    if (token.is(clang::tok::eof)) {
      break;
    }

    const std::size_t first = token.getLocation().getRawEncoding() - 1;
    const std::size_t last = first + token.getLength();
    const bool comment = token.is(clang::tok::comment);
    const bool literal = clang::tok::isStringLiteral(token.getKind()) ||
                         token.isOneOf(
                             clang::tok::char_constant, clang::tok::wide_char_constant,
                             clang::tok::utf8_char_constant, clang::tok::utf16_char_constant,
                             clang::tok::utf32_char_constant);
    if (comment) {
      const bool line = source.substr(first, 2) == "//";
      bool joined = false;
      const bool previous_line = !blocks.empty() && blocks.back().line;
      if (line && previous_line) {
        const auto between = source.substr(blocks.back().last, first - blocks.back().last);
        joined =
            std::count(between.begin(), between.end(), '\n') == 1 && Text::trim(between).empty();
      }

      if (joined) {
        blocks.back().last = last;
      } else {
        blocks.push_back({first, last, line});
      }
    }

    if (comment || literal) {
      for (std::size_t index = first; index < last; ++index) {
        const char character = result.code[index];
        if (character != '\n' && character != '\r') {
          result.code[index] = ' ';
        }
      }
    }
  }

  const auto lines = Text::lines(source);
  const auto code = Text::lines(result.code);
  std::vector<std::size_t> starts(1, 0);
  for (std::size_t index = 0; index < source.size(); ++index) {
    if (source[index] == '\n') {
      starts.push_back(index + 1);
    }
  }

  for (const auto& block : blocks) {
    const auto comment = source.substr(block.first, block.last - block.first);
    if (Text::normalize(comment).empty()) {
      continue;
    }

    const auto line = std::upper_bound(starts.begin(), starts.end(), block.first) - starts.begin();
    auto first =
        std::size_t(std::upper_bound(starts.begin(), starts.end(), block.last) - starts.begin());
    while (first < lines.size() && Text::trim(lines[first]).empty()) {
      ++first;
    }

    const auto last = extent(lines, code, first);
    std::string attached;
    for (std::size_t index = first; index < last; ++index) {
      attached += attached.empty() ? "" : "\n";
      attached.append(lines[index]);
    }

    result.comments.push_back(
        {std::string(path), unsigned(line), std::string(comment), unsigned(first + 1),
         std::move(attached)});
  }

  return result;
}
