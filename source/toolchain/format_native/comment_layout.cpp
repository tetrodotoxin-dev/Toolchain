// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/comment_layout.hpp"

#include "clang/Basic/LangOptions.h"
#include "clang/Lex/Lexer.h"
#include "llvm/Support/Unicode.h"
#include "toolchain/format_native/comments/text.hpp"

#include <cstddef>
#include <vector>

using namespace Toolchain::FormatNative;

struct LineComment {
  std::size_t start;
  std::size_t end;
  std::string_view prefix;
  std::string_view text;
};

static auto format_directive(std::string_view text) -> bool {
  return text == "clang-format off" || text == "clang-format on" ||
         text.starts_with("clang-format off:") || text.starts_with("clang-format on:");
}

static auto list_marker(std::string_view text) -> std::size_t {
  if (text.starts_with("- ") || text.starts_with("* ") || text.starts_with("+ ")) {
    return 2;
  }

  const auto end = text.find_first_not_of("0123456789");
  if (end != 0 && end < text.size() &&
      (text.substr(end).starts_with(". ") || text.substr(end).starts_with(") "))) {
    return end + 2;
  }

  return 0;
}

static auto preserve(std::string_view text) -> bool {
  return text.empty() || text.starts_with("Copyright ") || text == "Tetrodotoxin Project" ||
         text.starts_with("clang-format ") || text.starts_with("NOLINT") || text.starts_with('@') ||
         text.starts_with('\\') || text.starts_with('#') || text.ends_with('\\') ||
         text.starts_with("//") || text.starts_with("IWYU pragma:") || text.starts_with("TODO") ||
         text.ends_with(';') || text.ends_with('{') || text == "}";
}

static auto word_end(std::string_view text) -> std::size_t {
  bool quoted = false;
  for (std::size_t index = 0; index < text.size(); ++index) {
    const char character = text[index];
    if (character == '`') {
      quoted = !quoted;
    } else if (!quoted && (character == ' ' || character == '\t' || character == '\r')) {
      return index;
    }
  }

  return std::string_view::npos;
}

static auto collect(std::string_view source) -> std::vector<LineComment> {
  clang::LangOptions language;
  language.CPlusPlus = true;
  language.CPlusPlus11 = true;
  language.LineComment = true;

  const auto origin = clang::SourceLocation::getFromRawEncoding(1);
  clang::Lexer lexer(origin, language, source.data(), source.data(), source.data() + source.size());
  lexer.SetCommentRetentionState(true);

  std::vector<LineComment> result;
  for (clang::Token token;;) {
    lexer.LexFromRawLexer(token);
    if (token.is(clang::tok::eof)) {
      return result;
    }

    if (!token.is(clang::tok::comment)) {
      continue;
    }

    const std::size_t offset = token.getLocation().getRawEncoding() - origin.getRawEncoding();
    const auto line = source.substr(offset, token.getLength());
    const bool line_comment = line.starts_with("// ");
    const bool blank_comment = Comments::Text::trim(line) == "//";
    const bool block_comment = line.size() >= 4 && line.starts_with("/*") && line.ends_with("*/");
    const auto block_text =
        block_comment ? Comments::Text::trim(line.substr(2, line.size() - 4)) : std::string_view();
    const bool block_directive = format_directive(block_text);
    const auto line_text = line_comment ? line.substr(3) : std::string_view();
    const bool line_directive = format_directive(Comments::Text::trim(line_text));
    const bool directive = block_directive || line_directive;
    const bool standalone = token.isAtStartOfLine();
    if (!directive && !(standalone && (line_comment || blank_comment))) {
      continue;
    }

    const auto previous = offset == 0 ? std::string_view::npos : source.rfind('\n', offset - 1);
    const auto line_start = previous == std::string_view::npos ? 0 : previous + 1;
    const auto start = standalone ? line_start : offset;
    const auto prefix = source.substr(start, offset - start);
    const auto text = block_directive ? block_text : line_text;

    result.push_back({start, offset + line.size(), prefix, text});
  }
}

static auto append_words(
    std::string& output,
    std::string_view text,
    std::string_view prefix,
    std::string_view newline,
    std::size_t indent,
    unsigned width,
    std::size_t& column) -> void {
  const auto continuation = prefix.size() + 3 + indent;
  while (!text.empty()) {
    const auto end = word_end(text);
    const auto word = text.substr(0, end);
    const auto measured = llvm::sys::unicode::columnWidthUTF8(word);
    const auto word_width = measured < 0 ? word.size() : std::size_t(measured);
    if (column > continuation && column + 1 + word_width > width) {
      output += newline;
      output += prefix;
      output += "// ";
      output.append(indent, ' ');
      column = continuation;
    } else if (!output.ends_with(' ')) {
      output += ' ';
      ++column;
    }

    output += word;
    column += word_width;
    text =
        end == std::string_view::npos ? std::string_view() : Comments::Text::trim(text.substr(end));
  }
}

auto CommentLayout::reflow(std::string_view source, unsigned width) -> std::string {
  if (width == 0) {
    return std::string(source);
  }

  const auto lines = collect(source);
  std::string output;
  output.reserve(source.size());

  std::size_t previous_end = 0;
  std::size_t indent = 0;
  std::size_t column = 0;
  std::string_view prefix;
  std::string_view newline;
  bool paragraph = false;
  bool fenced = false;
  bool disabled = false;
  for (const auto& line : lines) {
    const auto gap = source.substr(previous_end, line.start - previous_end);
    const bool contiguous = gap == "\n" || gap == "\r\n";
    if (!contiguous) {
      fenced = false;
    }

    const auto text = Comments::Text::trim(line.text);
    const auto leading = line.text.find_first_not_of(' ');
    const auto marker = list_marker(text);
    const bool fence = text.starts_with("```") || text.starts_with("~~~");
    const bool directive = format_directive(text);
    const bool literal = !line.text.empty() && line.text.starts_with("    ") && indent != leading;

    // Benchmark tables align columns with spaces. Joining those lines would lose the column
    // positions.
    const auto column_gap = text.find("   ");
    const bool aligned = leading != 0 && marker == 0 && column_gap != std::string_view::npos;
    const bool keep = preserve(text);
    if (fenced || disabled || fence || directive || literal || aligned || keep) {
      output += gap;
      output += source.substr(line.start, line.end - line.start);
      paragraph = false;
      indent = 0;

      if (fence) {
        fenced = !fenced;
      }

      if (directive) {
        disabled = text.starts_with("clang-format off");
      }
    } else {
      const std::size_t base = marker == 0 ? leading : leading + marker;
      if (marker != 0 || !paragraph || !contiguous || line.prefix != prefix || leading != indent) {
        output += gap;
        output += line.prefix;
        output += "// ";
        output.append(leading, ' ');
        output += text.substr(0, marker);
        indent = base;
        prefix = line.prefix;
        newline = source.substr(line.end).starts_with("\r\n") ? "\r\n" : "\n";
        column = line.prefix.size() + 3 + base;
      }

      append_words(output, text.substr(marker), line.prefix, newline, indent, width, column);
      paragraph = true;
    }

    previous_end = line.end;
  }

  output += source.substr(previous_end);
  return output;
}
