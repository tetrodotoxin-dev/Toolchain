// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/directives.hpp"

#include <algorithm>
#include <set>
#include <string_view>
#include <utility>
#include <vector>

using namespace Toolchain::FormatNative;

struct Directive {
  unsigned first;
  unsigned last;
  std::string_view kind;
  std::string_view name;
};

static auto conditional(std::string_view kind) -> bool {
  return kind == "if" || kind == "ifdef" || kind == "ifndef" || kind == "elif" ||
         kind == "elifdef" || kind == "elifndef" || kind == "else" || kind == "endif";
}

static auto trim(std::string_view text) -> std::string_view {
  const std::size_t first = text.find_first_not_of(" \t\r\n");
  if (first == std::string_view::npos) {
    return {};
  }

  const std::size_t last = text.find_last_not_of(" \t\r\n");
  return text.substr(first, last - first + 1);
}

auto Directives::collect(
    const std::string& path,
    const std::string& source,
    const clang::ASTContext& context,
    clang::tooling::Replacements& replacements,
    Report& report) -> void {
  std::vector<unsigned> starts;
  std::vector<std::string_view> lines;
  std::size_t position = 0;
  while (position < source.size()) {
    const std::size_t newline = source.find('\n', position);
    const std::size_t end = newline == std::string::npos ? source.size() : newline + 1;
    starts.push_back(static_cast<unsigned>(position));
    lines.emplace_back(source.data() + position, end - position);
    position = end;
  }

  const clang::SourceManager& sources = context.getSourceManager();
  clang::Lexer lexer(
      sources.getLocForStartOfFile(sources.getMainFileID()), context.getLangOpts(), source.data(),
      source.data(), source.data() + source.size());
  std::vector<Directive> directives;
  unsigned consumed = 0;
  while (true) {
    clang::Token token;
    lexer.LexFromRawLexer(token);
    if (token.is(clang::tok::eof)) {
      break;
    }

    const unsigned offset = sources.getFileOffset(token.getLocation());
    if (offset < consumed || !token.is(clang::tok::hash) || !token.isAtStartOfLine()) {
      continue;
    }

    const unsigned line = static_cast<unsigned>(
        std::upper_bound(starts.begin(), starts.end(), offset) - starts.begin() - 1);
    unsigned last = line;

    // Backslash continuations belong to one directive. Paragraph breaks go outside that complete
    // logical line so they cannot change a macro body.
    while (last + 1 < lines.size() && trim(lines[last]).ends_with('\\')) {
      ++last;
    }

    consumed = last + 1 < starts.size() ? starts[last + 1] : static_cast<unsigned>(source.size());
    lexer.LexFromRawLexer(token);
    if (token.is(clang::tok::eof)) {
      break;
    }

    const unsigned kind = sources.getFileOffset(token.getLocation());
    if (kind >= consumed) {
      continue;
    }

    Directive directive(line, last, std::string_view(source.data() + kind, token.getLength()), {});
    if (directive.kind == "ifndef" || directive.kind == "define") {
      lexer.LexFromRawLexer(token);

      const unsigned name = sources.getFileOffset(token.getLocation());
      if (!token.is(clang::tok::eof) && name < consumed) {
        directive.name = std::string_view(source.data() + name, token.getLength());
      }
    }

    directives.push_back(directive);
  }

  std::set<unsigned> boundaries;
  const auto separate = [&](unsigned line) -> void {
    if (line == 0 || line >= lines.size()) {
      return;
    }

    const bool current_empty = trim(lines[line]).empty();
    const bool previous_empty = trim(lines[line - 1]).empty();
    if (!current_empty && !previous_empty) {
      boundaries.insert(starts[line]);
    }
  };

  for (std::size_t index = 0; index < directives.size(); ++index) {
    const Directive& directive = directives[index];
    if (conditional(directive.kind)) {
      separate(directive.first);

      bool guard = false;
      if (directive.kind == "ifndef" && index + 1 < directives.size()) {
        const Directive& next = directives[index + 1];
        guard = next.kind == "define" && next.first == directive.last + 1 &&
                !directive.name.empty() && next.name == directive.name;
      }

      if (!guard) {
        separate(directive.last + 1);
      }
    } else if (directive.kind == "define") {
      const bool adjoining = index != 0 && directives[index - 1].kind == "define" &&
                             directives[index - 1].last + 1 == directive.first;
      if (!adjoining) {
        const std::string_view before =
            directive.first == 0 ? std::string_view() : trim(lines[directive.first - 1]);
        const bool comment =
            before.starts_with("//") || before.starts_with("/*") || before.starts_with('*');
        const bool branch = index != 0 && conditional(directives[index - 1].kind) &&
                            directives[index - 1].last + 1 == directive.first;
        if (!comment && !branch) {
          separate(directive.first);
        }
      }

      const bool adjacent =
          index + 1 < directives.size() && directives[index + 1].first == directive.last + 1;
      const bool grouped = adjacent && (directives[index + 1].kind == "define" ||
                                        conditional(directives[index + 1].kind));
      if (!grouped) {
        separate(directive.last + 1);
      }
    }
  }

  for (const unsigned offset : boundaries) {
    bool present = false;
    for (const clang::tooling::Replacement& edit : replacements) {
      const bool at_boundary = edit.getOffset() == offset && edit.getLength() == 0;
      const bool blank = at_boundary && trim(edit.getReplacementText().str()).empty();
      if (blank) {
        present = true;
        break;
      }
    }

    if (present) {
      continue;
    }

    llvm::Error failure = replacements.add(clang::tooling::Replacement(path, offset, 0, "\n"));
    if (failure) {
      report.add(path, "directive rewrite failed: " + llvm::toString(std::move(failure)));
    }
  }
}
