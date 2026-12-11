// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/layout.hpp"

#include "clang/Format/Format.h"
#include "clang/Lex/Lexer.h"
#include "clang/Tooling/Core/Replacement.h"
#include "llvm/Support/Error.h"
#include "toolchain/format_native/comment_layout.hpp"

#include <cstddef>
#include <utility>
#include <vector>

using namespace Toolchain::FormatNative;

static auto join_opening_comments(std::string source, const clang::format::FormatStyle& style)
    -> std::string {
  std::vector<std::pair<unsigned, unsigned>> gaps;
  {
    const auto language = clang::format::getFormattingLangOpts(style);
    const auto origin = clang::SourceLocation::getFromRawEncoding(1);
    clang::Lexer lexer(
        origin, language, source.data(), source.data(), source.data() + source.size());
    lexer.SetCommentRetentionState(true);

    bool directive = false;
    bool after_opening = false;
    unsigned previous_end = 0;
    while (true) {
      clang::Token token;
      lexer.LexFromRawLexer(token);
      if (token.is(clang::tok::eof)) {
        break;
      }

      if (token.isAtStartOfLine()) {
        directive = token.is(clang::tok::hash);
      }

      if (directive) {
        after_opening = false;
        continue;
      }

      const unsigned offset = token.getLocation().getRawEncoding() - origin.getRawEncoding();
      const bool comment = token.is(clang::tok::comment);
      if (after_opening && comment) {
        const auto first = source.find('\n', previous_end);
        const auto last = source.rfind('\n', offset);
        if (first < last && last < offset) {
          const auto line_start = source[last - 1] == '\r' ? last - 1 : last;
          gaps.emplace_back(previous_end, unsigned(line_start) - previous_end);
        }
      }

      previous_end = offset + token.getLength();
      after_opening = token.is(clang::tok::l_brace);
    }
  }

  if (gaps.empty()) {
    return source;
  }

  std::string joined;
  joined.reserve(source.size());

  std::size_t first = 0;
  for (const auto& [offset, length] : gaps) {
    joined.append(source, first, offset - first);
    first = offset + length;
  }

  joined.append(source, first);
  return joined;
}

struct Layout::Style {
  clang::format::FormatStyle value;

  Style(clang::format::FormatStyle input) : value(std::move(input)) {}
};

Layout::Layout() = default;
Layout::~Layout() = default;

auto Layout::load(const std::string& source, Layout& layout, std::string& error) -> bool {
  auto value = clang::format::getChromiumStyle(clang::format::FormatStyle::LK_Cpp);
  const auto failure = clang::format::parseConfiguration(source, &value);
  if (failure) {
    error = "Cannot parse formatting configuration: " + failure.message();
    return false;
  }

  layout.style = std::make_unique<Style>(std::move(value));
  return true;
}

auto Layout::format(
    const std::string& path,
    const std::string& source,
    std::string& formatted,
    std::string& error) const -> bool {
  if (!style) {
    error = "formatting style has not been loaded";
    return false;
  }

  const clang::tooling::Range whole_file(0, static_cast<unsigned>(source.size()));
  const auto includes = clang::format::sortIncludes(style->value, source, {whole_file}, path);
  auto sorted = clang::tooling::applyAllReplacements(source, includes);
  if (!sorted) {
    error = llvm::toString(sorted.takeError());
    return false;
  }

  auto code_style = style->value;
  const bool reflow = !code_style.DisableFormat &&
                      code_style.ReflowComments == clang::format::FormatStyle::RCS_Always;
  if (reflow) {
    code_style.ReflowComments = clang::format::FormatStyle::RCS_IndentOnly;
  }

  const clang::tooling::Range sorted_file(0, static_cast<unsigned>(sorted->size()));
  const auto replacements = clang::format::reformat(code_style, *sorted, {sorted_file}, path);
  auto output = clang::tooling::applyAllReplacements(*sorted, replacements);
  if (!output) {
    error = llvm::toString(output.takeError());
    return false;
  }

  // LibFormat can add braces around an unbraced branch. Normalize its leading comment afterward so
  // the first formatting pass is already stable.
  formatted = join_opening_comments(std::move(*output), style->value);
  if (reflow) {
    formatted = CommentLayout::reflow(formatted, code_style.ColumnLimit);
  }

  return true;
}
