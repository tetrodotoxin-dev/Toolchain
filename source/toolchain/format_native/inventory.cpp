// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/inventory.hpp"

#include "llvm/Support/MemoryBuffer.h"
#include "toolchain/format_native/policy/tokens.hpp"
#include "toolchain/format_native/selection.hpp"

#include <filesystem>
#include <map>
#include <string_view>

using namespace Toolchain::FormatNative;

static auto identifier(std::string_view word) -> bool {
  if (word.empty()) {
    return false;
  }

  const char first = word.front();
  return (first >= 'A' && first <= 'Z') || (first >= 'a' && first <= 'z') || first == '_';
}

static auto skip_group(
    const std::vector<Policy::Tokens::Token>& tokens,
    std::size_t position,
    std::string_view opening,
    std::string_view closing) -> std::size_t {
  unsigned depth = 1;
  for (++position; position < tokens.size(); ++position) {
    const auto text = tokens[position].text;
    if (opening == "<" && text == "(") {
      position = skip_group(tokens, position, "(", ")") - 1;
    } else if (text == opening) {
      ++depth;
    } else if (text == closing || (opening == "<" && text == ">>")) {
      const unsigned count = text == ">>" ? 2 : 1;
      depth = depth > count ? depth - count : 0;
      if (depth == 0) {
        return position + 1;
      }
    }
  }

  return tokens.size();
}

static auto collect(
    const std::string& path,
    std::string_view source,
    std::map<std::string, std::map<std::string, unsigned>>& definitions) -> void {
  const Policy::Tokens scanned(source);
  const auto& tokens = scanned.values;
  std::size_t directive = 0;
  unsigned depth = 0;
  unsigned parentheses = 0;
  unsigned brackets = 0;
  for (std::size_t index = 0; index < tokens.size(); ++index) {
    if (directive < scanned.directives.size() && index == scanned.directives[directive].first) {
      index = scanned.directives[directive++].last - 1;
      continue;
    }

    const auto& token = tokens[index];
    if (token.literal) {
      continue;
    }

    if (token.text == "{") {
      ++depth;
    } else if (token.text == "}") {
      depth -= depth != 0;
    }

    parentheses += token.text == "(";
    parentheses -= token.text == ")" && parentheses != 0;
    brackets += token.text == "[";
    brackets -= token.text == "]" && brackets != 0;
    if (depth != 0 || parentheses != 0 || brackets != 0) {
      continue;
    }

    // Template parameters can contain `class` without defining a type.
    if (token.text == "template" && index + 1 < tokens.size() && tokens[index + 1].text == "<") {
      index = skip_group(tokens, index + 1, "<", ">") - 1;
      continue;
    }

    const bool tag = token.text == "class" || token.text == "struct" || token.text == "union" ||
                     token.text == "enum";
    if (!tag) {
      continue;
    }

    auto cursor = index + 1;
    if (cursor < tokens.size() &&
        (tokens[cursor].text == "class" || tokens[cursor].text == "struct")) {
      ++cursor;
    }

    while (cursor + 1 < tokens.size() && tokens[cursor].text == "alignas" &&
           tokens[cursor + 1].text == "(") {
      cursor = skip_group(tokens, cursor + 1, "(", ")");
    }

    const bool named = cursor < tokens.size() && identifier(tokens[cursor].text);
    if (!named) {
      continue;
    }

    std::string name(tokens[cursor++].text);
    while (cursor + 1 < tokens.size() && tokens[cursor].text == "::" &&
           identifier(tokens[cursor + 1].text)) {
      name += "::";
      name += tokens[cursor + 1].text;
      cursor += 2;
    }

    if (cursor < tokens.size() && tokens[cursor].text == "<") {
      cursor = skip_group(tokens, cursor, "<", ">");
    }

    if (cursor < tokens.size() && tokens[cursor].text == "final") {
      ++cursor;
    }

    const bool definition =
        cursor < tokens.size() && (tokens[cursor].text == "{" || tokens[cursor].text == ":");
    if (!definition) {
      continue;
    }

    while (cursor < tokens.size() && tokens[cursor].text != "{" && tokens[cursor].text != ";" &&
           tokens[cursor].text != "}") {
      ++cursor;
    }

    if (cursor < tokens.size() && tokens[cursor].text == "{") {
      definitions[name].try_emplace(path, token.line);
      index = cursor - 1;
    }
  }
}

auto Inventory::check(
    const std::string& root,
    const std::vector<std::string>& files,
    std::vector<Work::Result>& results) -> void {
  std::map<std::string, std::map<std::string, unsigned>> definitions;
  std::map<std::string, std::size_t> selected;
  bool workspace = false;
  for (std::size_t index = 0; index < files.size(); ++index) {
    const auto& path = files[index];
    if (!path.ends_with(".cpp")) {
      continue;
    }

    auto source = llvm::MemoryBuffer::getFile(path);
    if (!source) {
      results[index].report.add(
          path, "cannot read implementation types: " + source.getError().message());
      continue;
    }

    selected.emplace(path, index);
    collect(path, (*source)->getBuffer(), definitions);

    const auto relative = std::filesystem::path(path).lexically_relative(root);
    workspace |= !relative.empty() && relative.is_relative() && *relative.begin() != "..";
  }

  if (definitions.empty()) {
    return;
  }

  std::vector<std::string> candidates;
  std::string error;
  if (workspace) {
    const bool resolved = Selection::resolve(root, {}, candidates, error);
    if (!resolved) {
      results.front().report.add(root, "cannot inspect implementation types: " + error);
      return;
    }
  }

  // Keep the selected names fixed while other files add their observations.
  std::vector<std::string_view> names;
  for (const auto& [name, owners] : definitions) {
    const auto separator = name.rfind("::");
    names.emplace_back(name.data() + (separator == std::string::npos ? 0 : separator + 2));
  }

  for (const auto& path : candidates) {
    if (!path.ends_with(".cpp") || selected.contains(path)) {
      continue;
    }

    auto source = llvm::MemoryBuffer::getFile(path);
    if (!source) {
      results.front().report.add(
          path, "cannot read implementation types: " + source.getError().message());
      continue;
    }

    // Most implementation files cannot define any selected type. Looking for
    // its final name avoids lexing those files while preserving exact checks.
    bool relevant = false;
    for (const auto leaf : names) {
      if ((*source)->getBuffer().contains(leaf)) {
        relevant = true;
        break;
      }
    }

    if (relevant) {
      collect(path, (*source)->getBuffer(), definitions);
    }
  }

  for (const auto& [name, owners] : definitions) {
    if (owners.size() < 2) {
      continue;
    }

    std::string locations;
    for (const auto& [path, line] : owners) {
      locations += (locations.empty() ? "" : ", ") + path + ":" + std::to_string(line);
    }

    for (const auto& [path, line] : owners) {
      const auto position = selected.find(path);
      if (position != selected.end()) {
        results[position->second].report.add(
            path + ":" + std::to_string(line),
            "implementation type '" + name + "' is defined in multiple .cpp files (" + locations +
                "); move one shared definition to a header or give distinct fixtures distinct "
                "names");
      }
    }
  }
}
