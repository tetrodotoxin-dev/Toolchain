// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/comments/inspection.hpp"

#include "toolchain/format_native/comments/context.hpp"
#include "toolchain/format_native/comments/pattern.hpp"
#include "toolchain/format_native/comments/scan.hpp"
#include "toolchain/format_native/comments/text.hpp"

#include <algorithm>
#include <set>

using namespace Toolchain::FormatNative;

static auto repeats_view_lifetime(const Comments::Source& comment) -> bool {
  const auto text = Comments::Text::normalize(comment.comment);
  const bool restatement = Comments::Pattern::full(
      R"((?:(?:the )?caller (?:must )?keep(?:s)? (?:the |an? )?(?:input |source )?View(?: storage)? )"
      R"((?:alive|accessible|valid)|(?:the |an? )?(?:input |source )?View(?: storage)? )"
      R"((?:must remain|must stay|remains|stays) (?:alive|accessible|valid)) )"
      R"((?:until (?:the )?(?:call|function|construction|operation|transfer) returns|)"
      R"(for (?:the |its )?(?:entire |whole )?(?:call|duration of the (?:call|operation))|)"
      R"(throughout (?:the )?(?:call|operation))\.?)",
      text);
  if (!restatement) {
    return false;
  }

  const bool view_declaration = Comments::Pattern::has(
      R"(^\s*(?:template\s*<[^>]*>\s*)?(?:class|struct)\s+(?:View|Bytes|Vector|Matrix)\b)",
      comment.attached, false);
  return !view_declaration;
}

auto Comments::Inspection::collect(std::string_view path, std::string_view source) -> Result {
  Result result;
  const auto scanned = Scan::collect(path, source);
  std::set<unsigned> constructors;
  std::set<unsigned> primary_types;
  for (const auto& comment : scanned.comments) {
    result.verdicts.push_back(Context::classify(comment, scanned.code));

    const auto constructor = Context::explicit_constructor(comment);
    if (constructor != 0) {
      constructors.insert(constructor);
    }

    const auto primary = Context::primary(comment);
    if (!primary.empty()) {
      for (const auto& match : Pattern::all(
               R"(\b(?:class|struct)\s+([A-Za-z_][A-Za-z0-9_]*)\b)", comment.attached, false)) {
        if (match.groups[1] == primary) {
          const auto prefix = std::string_view(comment.attached).substr(0, match.first);
          primary_types.insert(
              comment.attached_line + unsigned(std::count(prefix.begin(), prefix.end(), '\n')));
        }
      }
    }

    if (Pattern::has(R"(\bborrowed\b)", comment.comment)) {
      result.issues.push_back(
          {comment.line,
           "borrowed is prohibited comment terminology; describe the actual access and lifetime"});
    }

    if (repeats_view_lifetime(comment)) {
      result.issues.push_back(
          {comment.line, "explain copying or allocation instead of restating the View contract"});
    }
  }

  const auto missing = [&](unsigned line, const char* name) {
    Verdict verdict;
    verdict.path = path;
    verdict.line = line;
    verdict.score = 100;
    verdict.signals.push_back({name, 100});
    result.verdicts.push_back(std::move(verdict));
  };

  for (const auto& match : Pattern::all(
           R"((?m)^[ \t]*(?:(?:\[\[[^\n]*\]\]|consteval|constexpr|friend|)"
           R"(inline)\s+)*explicit(?:\s*\([^{};\n]*\))?\s+(?!operator\b)[A-Za-z_][A-Za-z0-)"
           R"(9_]*\s*\()",
           scanned.code, false)) {
    const unsigned line =
        1 + unsigned(std::count(scanned.code.begin(), scanned.code.begin() + match.first, '\n'));
    if (!constructors.contains(line)) {
      missing(line, "unjustified explicit constructor");
    }
  }

  const auto expected = Context::primary_name(path);
  if (!expected.empty()) {
    for (const auto& match :
         Pattern::all(R"(\b(?:class|struct)\s+([A-Za-z_][A-Za-z0-9_]*)\b)", scanned.code, false)) {
      if (Text::lower(match.groups[1]) != expected) {
        continue;
      }

      const auto opening = scanned.code.find('{', match.last);
      const auto ending = scanned.code.find(';', match.last);
      if (opening == std::string::npos || (ending != std::string::npos && ending < opening)) {
        continue;
      }

      const unsigned line =
          1 + unsigned(std::count(scanned.code.begin(), scanned.code.begin() + match.first, '\n'));
      if (!primary_types.contains(line)) {
        missing(line, "missing primary type contract");
      }
    }
  }

  const auto before = [](const Verdict& left, const Verdict& right) {
    return left.line < right.line;
  };

  std::stable_sort(result.verdicts.begin(), result.verdicts.end(), before);
  return result;
}
