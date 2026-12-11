// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/comments/context.hpp"

#include "toolchain/format_native/comments/contracts.hpp"
#include "toolchain/format_native/comments/pattern.hpp"
#include "toolchain/format_native/comments/prose.hpp"
#include "toolchain/format_native/comments/text.hpp"

#include <algorithm>
#include <filesystem>

using namespace Toolchain::FormatNative;

static auto path_part(std::string_view path, std::string_view word) -> bool {
  auto spelling = Comments::Text::lower(path);
  std::replace(spelling.begin(), spelling.end(), '\\', '/');
  return ("/" + spelling + "/").find("/" + std::string(word) + "/") != std::string::npos;
}

auto Comments::Context::primary_name(std::string_view path) -> std::string {
  const std::filesystem::path location(path);
  if (location.extension() != ".hpp") {
    return {};
  }

  return Text::lower(Pattern::replace("[^A-Za-z0-9]", location.stem().string(), "", false));
}

auto Comments::Context::primary(const Source& source) -> std::string {
  const auto expected = primary_name(source.path);
  if (expected.empty()) {
    return {};
  }

  for (const auto& match :
       Pattern::all(R"(\b(?:class|struct)\s+([A-Za-z_][A-Za-z0-9_]*)\b)", source.attached, false)) {
    const bool intervening = Pattern::has(
        R"([{};#]|\bnamespace\b)", std::string_view(source.attached).substr(0, match.first), false);
    const bool named = Text::lower(match.groups[1]) == expected;
    if (named && !intervening) {
      return std::string(match.groups[1]);
    }
  }

  return {};
}

auto Comments::Context::explicit_constructor(const Source& source) -> unsigned {
  Pattern::Match match;
  if (!Pattern::find(
          R"((?m)^[ \t]*(?:(?:\[\[[^\n]*\]\]|consteval|constexpr|friend|)"
          R"(inline)\s+)*explicit(?:\s*\([^{};\n]*\))?\s+(?!operator\b)[A-Za-z_][A-Za-z0-)"
          R"(9_]*\s*\()",
          source.attached, match, false)) {
    return 0;
  }

  const auto prefix = std::string_view(source.attached).substr(0, match.first);
  if (!Pattern::full(R"(\s*(?:template\s*<[^;{}]*>\s*)*)", prefix, false)) {
    return 0;
  }

  return source.attached_line + unsigned(std::count(prefix.begin(), prefix.end(), '\n'));
}

static auto function(
    const Comments::Source& source,
    std::string_view comment,
    Comments::Verdict& verdict) -> void {
  Comments::Pattern::Match declaration;
  if (!Comments::Pattern::find(
          R"(\bauto\s+([A-Za-z_][A-Za-z0-9_]*)\s*\()", source.attached, declaration, false)) {
    return;
  }

  const auto name = declaration.groups[1];
  const auto count =
      Comments::Pattern::all(
          "`(?:[A-Za-z_][A-Za-z0-9_]*::)*" + Comments::Pattern::escape(name) + "`", comment, false)
          .size();
  if (count != 0) {
    verdict.add("self referential function comment", int(count) * 5);
  }

  const bool destination = Comments::Pattern::has(R"(\bdestination\b)", source.attached);
  const bool value = Comments::Pattern::has(R"(\bsource\b)", source.attached);
  const bool relocation = name == "relocate";
  if (!relocation || !destination || !value) {
    return;
  }

  const bool names_destination = Comments::Pattern::has("`destination`", comment);
  const bool names_source = Comments::Pattern::has("`source`", comment);
  const bool lifetime = Comments::Pattern::has(
      R"(\b(?:allocation|Arena|block|capacity|lifetime|owner|release|remit|reset|storage)\b)",
      comment);
  if (!names_destination || !names_source || !lifetime) {
    verdict.add("incomplete relocation contract", 60);
  }

  if (Comments::Pattern::has(
          R"(\bwhen that expression is valid\b|\brejects? (?:constant source|rvalue|)"
          R"(lvalue) construction\b|\bconstructed from (?:the |an? )?(?:constant source|)"
          R"(rvalue|lvalue)\b)",
          comment)) {
    verdict.add("type trait narration", 45);
  }
}

static auto anchors(
    const Comments::Source& source,
    std::string_view comment,
    bool declaration,
    Comments::Verdict& verdict) -> void {
  std::vector<std::string_view> lines;
  for (const auto line : Comments::Text::lines(source.attached)) {
    if (!Comments::Text::trim(line).empty()) {
      lines.push_back(line);
    }
  }

  for (const std::string_view term :
       {"binding", "column", "index", "lane", "location", "offset", "row", "slot"}) {
    if (!Comments::Pattern::has("\\b" + std::string(term) + "\\b", comment)) {
      continue;
    }

    std::vector<std::string> numbers;
    const char* words[] = {"zero", "one", "two", "three", "four"};

    for (unsigned index = 0; index < 5; ++index) {
      if (Comments::Pattern::has("\\b" + std::string(words[index]) + "\\b", comment)) {
        numbers.push_back(std::to_string(index));
      }
    }

    for (const auto& match : Comments::Pattern::all(R"(\b\d+\b)", comment, false)) {
      numbers.emplace_back(match.groups[0]);
    }

    for (std::size_t index = 0; index < lines.size(); ++index) {
      const auto separated = Comments::Text::lower(
          Comments::Pattern::replace(R"((?<=[a-z0-9])(?=[A-Z]))", lines[index], " ", false));
      bool numbered = numbers.empty();
      for (const auto& number : numbers) {
        numbered = numbered || lines[index].find(number) != std::string_view::npos;
      }

      if (separated.find(term) != std::string::npos && numbered) {
        if (index >= 3 && !declaration) {
          verdict.add("distant code anchor", 20);
        }

        break;
      }
    }
  }
}

static auto paragraph(
    const Comments::Source& source,
    std::string_view comment,
    Comments::Verdict& verdict) -> void {
  unsigned operations = 0;
  for (const auto line : Comments::Text::lines(source.attached)) {
    operations += Comments::Pattern::has(
        R"((?<![=!<>])=(?!=)|\b(?:if|for|while|switch)\s*\(|\b[A-Za-z_][A-Za-z0-9_:]*\s*\()", line,
        false);
  }

  const auto name = std::filesystem::path(source.path).filename().string();
  const bool reasoning = Comments::Pattern::has(
      R"(\b(?:because|before|cannot|must|only if|rather than|since|so|therefore|)"
      R"(until|while|without)\b)",
      comment);
  const bool lifetime = Comments::Pattern::has(
      R"(\b(?:caller|lifetime|owns?|preserv(?:e|es|ed|ing)|retain(?:s|ed|ing)?|)"
      R"(release(?:s|d|ing)?|version\s+\w+)\b)",
      comment);
  const bool build_file = name == "BUILD" || name == "BUILD.bazel";
  const auto word_count = Comments::Text::words(comment).size();
  if (operations >= 6 && !build_file && word_count <= 35 && !reasoning && !lifetime) {
    verdict.add("underexplained source paragraph", 15);
  }

  Comments::Pattern::Match declaration;
  const bool domain_type = Comments::Pattern::find(
      R"(\b(?:class|struct)\s+(Program|Kernel|Buffer|Context|Image|Module|Runtime)\b)",
      source.attached, declaration, false);
  bool domain = false;
  bool named = false;
  for (const std::string_view word : {"cuda", "godot", "vulkan", "wayland", "win32"}) {
    if (path_part(source.path, word)) {
      domain = true;

      const bool present = Comments::Pattern::has("\\b" + std::string(word) + "\\b", comment);
      named = named || present;
    }
  }

  if (domain_type && domain && !named) {
    verdict.add("missing domain anchor", 20);
  }

  const bool abstract = Comments::Pattern::has(R"(\bbound Abstract\b)", comment);
  if (abstract && source.attached.find("ttx_binding_status") != std::string::npos &&
      source.attached.find("ttx_storage") != std::string::npos &&
      source.attached.find("ttx_abstract") == std::string::npos) {
    verdict.add("misnamed binding result", 20);
  }
}

auto Comments::Context::classify(const Source& source, std::string_view code) -> Verdict {
  auto verdict = Prose::classify(source.comment);
  verdict.path = source.path;
  verdict.line = source.line;

  const auto comment = Text::normalize(source.comment);
  const auto count = Text::words(comment).size();
  const auto technical = Text::technical(comment);
  const bool borrowed = Pattern::has(R"(\bborrow(?:s|ed|ing)?\b)", comment);
  const bool perimortem = path_part(source.path, "perimortem");
  if (perimortem && borrowed) {
    verdict.add("prohibited Perimortem borrowing alias", 100, 60);
  }

  const bool conversion = Pattern::has(
      R"(\b(?:call site|construct(?:ion|or) syntax|convert(?:ed|ing|s)?|conversion|)"
      R"(implicit(?:ly)?)\b)",
      comment);
  const bool explicit_words = Pattern::has(R"(\bexplicit construction\b)", comment);
  const bool boundary =
      Pattern::has(R"(\b(?:distinguishes?|exposes?|keeps?|makes?|prevents?|requires?)\b)", comment);
  const bool constructor = explicit_constructor(source) != 0;
  if (constructor && !conversion && !(explicit_words && boundary)) {
    verdict.add("unjustified explicit constructor", 100);
  }

  const bool oracle = Pattern::has(
      R"(\b(?:boundary|cannot|different|empty|exact|fail(?:s|ed|ure)?|independent|)"
      R"(invalid|malformed|must|neither|only|optional|either|dangling|destruction|)"
      R"(discard(?:s|ed|ing)?|leak|preserv(?:e|es|ed|ing)|refusal|reject(?:s|ed|)"
      R"(ing)?|same|unchanged|without)\b)",
      comment);
  const bool validation = path_part(source.path, "validation");
  if (validation && count >= 8 && (technical >= 2 || oracle)) {
    verdict.add("validation oracle", -12);
  }

  const auto extension = std::filesystem::path(source.path).extension().string();
  const bool header =
      extension == ".h" || extension == ".hh" || extension == ".hpp" || extension == ".hxx";
  const bool guarantee = Pattern::has(
      R"(\b(?:cannot|empty|fails?|invalid|must|preserv(?:e|es|ed|ing)|returns?|)"
      R"(stops?|until|when)\b)",
      comment);
  const bool type = Pattern::has(R"(\b(?:class|struct|enum|typedef)\b)", source.attached);
  const bool declaration = header && (technical >= 2 || guarantee) &&
                           (source.attached.find(';') != std::string::npos || type);
  if (declaration) {
    verdict.add("declaration contract", -10);
  }

  // Short operation contracts need no padding because the function declaration already identifies
  // their parameters and result.
  const bool operation = Pattern::has(
      R"(^(?:Copies|Moves|Reads|Writes|Reports|Returns|Sets|Compares|Converts|)"
      R"(Allocates|Releases|Formats|Parses|Decodes|Encodes|Constructs)\b)",
      comment, false);
  const bool operation_declaration = Pattern::has(
      R"(^\s*(?:(?:static|inline|constexpr|consteval)\s+|(?:EXPORTED|IMPORTED)\([^)]*\)\s*)*)"
      R"((?:auto|void\s*\*?|[A-Za-z_][A-Za-z_0-9:]*(?:\s*\*)?)\s+[A-Za-z_][A-Za-z_0-9]*\s*\()",
      source.attached, false);
  if (count >= 5 && count <= 12 && operation && operation_declaration) {
    verdict.add("concise operation contract", -20);
  }

  function(source, comment, verdict);

  const auto stem = Text::lower(std::filesystem::path(source.path).stem().string());
  const bool values = Pattern::has(R"(\belements?\b)", comment);
  const bool memory = path_part(source.path, "memory");
  if (memory &&
      (stem.find("vector") != std::string::npos || stem.find("bytes") != std::string::npos) &&
      values) {
    verdict.add("container value alias", 45);
  }

  const auto name = primary(source);
  const bool evidence = Pattern::has(
      R"(\b(?:because|cannot|lifetime|must|only|ownership|rather than|requires?|)"
      R"(since|until|valid|without)\b|`[^`]+`|)"
      R"(\b[A-Za-z_][A-Za-z0-9_]*::[A-Za-z_:0-9]*)",
      comment);
  if (!name.empty() && count <= 35 && technical < 2 && !evidence) {
    verdict.add("thin primary type contract", 25);
  }

  if (!name.empty()) {
    Contracts::collect(source, name, comment, verdict);

    const auto inventory =
        Pattern::all(
            R"(`[^`]+`\s+(?:adds?|creates?|gets?|performs?|reads?|removes?|returns?|selects?|writes?)\b)",
            comment)
            .size();
    if (inventory >= 2) {
      verdict.add("primary type method inventory", 60);
    }

    if (Pattern::has(R"(\boperation belongs here\b|\bbelong elsewhere\b)", comment)) {
      verdict.add("meta abstraction instruction", 25);
    }
  }

  anchors(source, comment, declaration, verdict);
  paragraph(source, comment, verdict);
  Contracts::policy(source, code, verdict);
  verdict.finish();
  return verdict;
}
