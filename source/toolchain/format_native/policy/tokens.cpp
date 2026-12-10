// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/policy/tokens.hpp"

#include "clang/Basic/LangOptions.h"
#include "clang/Lex/Lexer.h"
#include "llvm/Support/MemoryBuffer.h"

using namespace Toolchain::FormatNative;

Policy::Tokens::Tokens(std::string_view source) {
  clang::LangOptions language;
  language.CPlusPlus = true;
  language.CPlusPlus11 = true;
  language.CPlusPlus20 = true;
  language.LineComment = true;

  const auto buffer = llvm::MemoryBuffer::getMemBufferCopy(source);
  const auto origin = clang::SourceLocation::getFromRawEncoding(1);
  clang::Lexer lexer(
      origin, language, buffer->getBufferStart(), buffer->getBufferStart(), buffer->getBufferEnd());
  std::size_t position = 0;
  unsigned line = 1;
  while (true) {
    clang::Token token;
    lexer.LexFromRawLexer(token);
    if (token.is(clang::tok::eof)) {
      break;
    }

    const unsigned offset = token.getLocation().getRawEncoding() - origin.getRawEncoding();
    while (position < offset) {
      line += source[position++] == '\n';
    }

    const bool wide =
        token.is(clang::tok::wide_string_literal) || token.is(clang::tok::wide_char_constant);
    values.push_back(Token(
        source.substr(offset, token.getLength()), offset, line, token.isLiteral(), wide,
        token.isAtStartOfLine()));
  }

  for (std::size_t index = 0; index + 1 < values.size(); ++index) {
    const bool hash = values[index].text == "#";
    const bool starts_line = values[index].starts_line;
    if (!hash || !starts_line) {
      continue;
    }

    std::size_t end = source.find('\n', values[index].offset);
    while (end != std::string_view::npos) {
      const auto final = end != 0 && source[end - 1] == '\r' ? end - 1 : end;
      if (final == 0 || source[final - 1] != '\\') {
        break;
      }

      end = source.find('\n', end + 1);
    }

    std::size_t last = index + 1;
    while (last < values.size() && values[last].offset < end) {
      ++last;
    }

    if (last > index + 1) {
      directives.push_back(Directive(values[index + 1].text, index, last));
      index = last - 1;
    }
  }
}
