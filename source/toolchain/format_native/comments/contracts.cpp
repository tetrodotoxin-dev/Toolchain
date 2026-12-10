// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/comments/contracts.hpp"

#include "toolchain/format_native/comments/pattern.hpp"
#include "toolchain/format_native/comments/text.hpp"

#include <map>
#include <set>

using namespace Toolchain::FormatNative;

static auto canonical(
    const Comments::Source& source,
    std::string_view comment,
    std::string_view name,
    std::string_view opening,
    bool representation,
    Comments::Verdict& verdict) -> void {
  Comments::Pattern::Match ending;
  const bool sentence = Comments::Pattern::find(R"([.!?](?:\s|$))", opening, ending);
  const auto first = sentence ? opening.substr(0, ending.first) : opening;
  const bool normalized = Comments::Pattern::has(
      R"(\b(?:canonical(?:ize[sd]?|ization|ly)?|normaliz(?:e[sd]?|ation))\b)", first);
  const bool named = Comments::Pattern::has(
      "\\b" + Comments::Pattern::escape(name) +
          R"(\b[^.!?]{0,120}\b(?:canonical(?:ize[sd]?|ization|ly)?|normaliz(?:e[sd]?|ation))\b)",
      first);
  if (!(representation && normalized) && !named) {
    return;
  }

  const bool validity = Comments::Pattern::has(
      R"(\b(?:accept(?:s|ed|ing)?|cannot|invalid|must|only|reject(?:s|ed|ing)?|)"
      R"(require(?:s|d|ing)?)\b)",
      comment);
  const bool identity = Comments::Pattern::has(
      R"(\b(?:equivalen(?:ce|t)|identity|same\b[^.]{0,60}\bform|one\b[^.]{0,60}\brepresentation)\b)",
      comment);
  const bool materialization = Comments::Pattern::has(
      R"(\b(?:emit(?:s|ted|ting|ission)?|native|prefix|separator|serializ(?:e[sd]?|)"
      R"(ation)|syntax)\b)",
      comment);
  if (!validity || !identity || !materialization) {
    verdict.add("underspecified canonical form", 60, 60);
  }

  std::string_view surface(source.attached);
  std::string indent = R"([ \t]*)";
  Comments::Pattern::Match section;
  if (Comments::Pattern::find(R"((?m)^([ \t]*)public:\s*$)", surface, section, false)) {
    indent = Comments::Pattern::escape(std::string(section.groups[1]) + " ");

    const auto private_pattern =
        "(?m)^" + Comments::Pattern::escape(section.groups[1]) + R"(private:\s*$)";
    surface.remove_prefix(section.last);
    if (Comments::Pattern::find(private_pattern, surface, section, false)) {
      surface = surface.substr(0, section.first);
    }
  }

  const auto constructor = "(?m)^" + indent + R"((?![ \t])[^\n;{}]*?(?<!~)\b)" +
                           Comments::Pattern::escape(name) + R"(\s*\(([^)]*)\)([^;{\n]*))";
  for (const auto& match : Comments::Pattern::all(constructor, surface, false)) {
    const bool same_type = match.groups[1].find(name) != std::string_view::npos;
    const bool deleted = Comments::Pattern::has(R"(=\s*delete\b)", match.groups[2]);
    if (!same_type && !deleted) {
      verdict.add("unexplained validated state", 60, 60);
      break;
    }
  }
}

static auto bounds(
    const Comments::Source& source,
    std::string_view comment,
    Comments::Verdict& verdict) -> void {
  const bool bound = Comments::Pattern::has(
      R"(\bstatic\s+constexpr\b[^;\n]*\b(?:max(?:imum)?_(?:bytes|capacity|count|)"
      R"(size)|(?:bytes|capacity|count|size)_limit)\s*=)",
      source.attached, false);
  const bool extent = Comments::Pattern::has(
      R"(\b(?:at most|bound(?:ary)?|exceed(?:s|ed|ing)?|limit(?:s|ed|ing)?|maximum|)"
      R"(over limit|up to)\b)",
      comment);
  const bool reason = Comments::Pattern::has(
      R"(\b(?:because|so that|therefore|to avoid|to keep|without)\b)", comment);
  const bool failure = Comments::Pattern::has(
      R"(\b(?:fail(?:s|ed|ure)?|invalid|none|reject(?:s|ed|ing)?)\b)", comment);
  if (bound && (!extent || !reason || !failure)) {
    verdict.add("unexplained public bound", 60, 60);
  }
}

static auto policies(std::string_view comment, Comments::Verdict& verdict) -> void {
  if (Comments::Pattern::has(
          R"(\b(?:provides?|supplies?)\s+no\b[^.!?]{0,80},[^.!?]{0,80},[^.!?]{0,120}\b(?:and|or)\b)",
          comment)) {
    verdict.add("negative capability inventory", 50);
  }

  std::set<std::string_view> actors;
  unsigned sentences = 0;
  std::size_t first = 0;
  auto endings = Comments::Pattern::all(R"([.!?](?:\s|$))", comment);
  endings.push_back({comment.size(), comment.size(), {}});
  for (const auto& end : endings) {
    Comments::Pattern::Match assignment;
    const auto sentence = comment.substr(first, end.first - first);
    first = end.last;
    if (!Comments::Pattern::find(
            R"(^\s*([A-Z][A-Za-z0-9_]*(?:(?:,\s*|\s+and\s+|)"
            R"(,\s+and\s+)[A-Z][A-Za-z0-9_]*)*)(?:\s+(?:policies|implementations|)"
            R"(variants))?\s+(?:allocates?|constructs?|defaults?|ends?|keeps?|owns?|)"
            R"(reclaims?|releases?|requires?|reserves?|retains?|supplies?|uses?)\b)",
            sentence, assignment, false)) {
      continue;
    }

    ++sentences;
    for (const auto& match :
         Comments::Pattern::all(R"(\b[A-Z][A-Za-z0-9_]*\b)", assignment.groups[1], false)) {
      actors.insert(match.groups[0]);
    }
  }

  const bool variants =
      Comments::Pattern::has(R"(\b(?:policies|implementations|variants)\b)", comment);
  if (variants && sentences >= 2 && actors.size() >= 2) {
    verdict.add("foreign policy invariants", 70);
  }
}

static auto destruction(std::string_view comment, Comments::Verdict& verdict) -> void {
  const bool suppression = Comments::Pattern::has(
      R"(\b(?:does not|do not|never)\s+(?:call|invoke)\s+(?:(?:individual|object|)"
      R"(element)\s+)?destructors?\b|\b(?:calls?|invokes?)\s+no\s+(?:(?:individual|)"
      R"(object|element)\s+)?destructors?\b|\bwithout\s+(?:calling|)"
      R"(invoking)\s+(?:(?:individual|object|element)\s+)?destructors?\b|)"
      R"(\bno\s+(?:(?:individual|object|element)\s+)?destructors?\s+(?:run|runs|)"
      R"(are called)\b)",
      comment);
  const bool invalidation = Comments::Pattern::has(
      R"(\binvalidates?\b|\breset ends\b|\baccess (?:ends?|promise|promises)\b|)"
      R"(\bno longer (?:accessible|available|valid)\b|\bcannot (?:be )?(?:accessed|)"
      R"(inspected|used)\b|\buntil (?:the )?Arena resets\b|)"
      R"(\bpointers?\b[^.]{0,100}\buntil\b[^.]{0,50}\breset)",
      comment);
  const bool resources = Comments::Pattern::has(
      R"(\bindependently owned resources?\b|\b(?:objects?|)"
      R"(values?) owned by the same Arena\b|\bstate governed by the same Arena\b|)"
      R"(\b(?:cannot|must not) (?:depend|rely) on\b[^.]{0,80}\bdestructors?\b[^.]{0,6)"
      R"(0}\brelease\b)",
      comment);
  if (suppression && !invalidation) {
    verdict.add("destructor suppression without invalidation", 55);
  }

  if (suppression && !resources) {
    verdict.add("destructor suppression without resource boundary", 55);
  }
}

auto Comments::Contracts::collect(
    const Source& source,
    std::string_view name,
    std::string_view comment,
    Verdict& verdict) -> void {
  const auto paragraphs = Text::paragraphs(source.comment);
  const std::string_view opening = paragraphs.empty() ? comment : paragraphs[0];
  const bool literal = Pattern::has(
      "^(?:(?:A|An|The)\\s+)?" + Pattern::escape(name) +
          R"(\s+(?:is|owns|contains|holds|stores|wraps)\b)",
      opening);
  const bool purpose = Pattern::has(
      R"(\b(?:because|decouples?|exists to|lets?|allows?|rather than|separates?|)"
      R"(so that|therefore|unifies?|without duplicating)\b)",
      opening);
  const bool representation = Pattern::has(R"(^(?:Contains?|Holds?|Stores?|Wraps?)\b)", opening);
  if (representation && !purpose) {
    verdict.add("primary representation before purpose", 60, 60);
  }

  canonical(source, comment, name, opening, representation, verdict);
  bounds(source, comment, verdict);

  std::set<std::string_view> variants;
  for (const auto& match : Pattern::all(R"(\b[A-Z][A-Za-z0-9_]*\b)", opening, false)) {
    const auto value = match.groups[0];
    const bool article = value == "A" || value == "An" || value == "The";
    const bool owner = value == name;
    if (!article && !owner) {
      variants.insert(value);
    }
  }

  const bool inventory =
      Pattern::has(R"(\b(?:implementations?|polic(?:y|ies)|variants?)\b)", opening);
  if (literal && variants.size() >= 3 && inventory && !purpose) {
    verdict.add("implementation inventory before purpose", 70);
  }

  policies(comment, verdict);
  destruction(comment, verdict);
}

auto Comments::Contracts::policy(const Source& source, std::string_view code, Verdict& verdict)
    -> void {
  const bool type =
      Pattern::has(R"(\b(?:class|struct)\s+[A-Za-z_][A-Za-z0-9_]*)", source.attached, false);
  if (code.empty() || source.attached.find("policy_type") == std::string::npos || !type) {
    return;
  }

  std::set<std::string_view> hooks;
  for (const auto& match : Pattern::all(
           R"((?:get_policy\s*\(\s*\)\s*\.|policy_type\s*::)\s*([A-Za-z_][A-Za-z0-9_]*)\s*\()",
           code, false)) {
    hooks.insert(match.groups[1]);
  }

  if (hooks.size() < 2) {
    return;
  }

  std::vector<std::string> lines;
  for (auto line : Text::lines(source.comment)) {
    Pattern::Match marker;
    if (Pattern::find(R"(^\s*(?://|#)(.*)$)", line, marker, false)) {
      line = marker.groups[1];
    }

    lines.emplace_back(line);
  }

  for (const auto hook : hooks) {
    std::size_t signature = lines.size();
    const auto expression = "^ {2}auto\\s+" + Pattern::escape(hook) + R"(\s*\()";
    for (std::size_t index = 0; index < lines.size(); ++index) {
      if (Pattern::has(expression, lines[index], false)) {
        signature = index;
        break;
      }
    }

    if (signature == lines.size()) {
      verdict.add("incomplete policy extension contract", 65);
      return;
    }

    std::size_t index = signature + 1;
    while (index < lines.size() && Text::normalize(lines[index]).empty()) {
      ++index;
    }

    std::string explanation;
    while (index < lines.size() && !Text::normalize(lines[index]).empty()) {
      if (!Pattern::has(R"(^ {4}\S)", lines[index], false)) {
        verdict.add("incomplete policy extension contract", 65);
        return;
      }

      explanation += lines[index++] + "\n";
    }

    if (Text::words(Text::normalize(explanation)).size() < 5) {
      verdict.add("incomplete policy extension contract", 65);
      return;
    }
  }
}
