// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/comments/text.hpp"

#include "toolchain/format_native/comments/pattern.hpp"

#include <utility>

using namespace Toolchain::FormatNative;

auto Comments::Text::trim(std::string_view source) -> std::string_view {
  const auto first = source.find_first_not_of(" \t\r\n\v\f");
  if (first == std::string_view::npos) {
    return {};
  }

  return source.substr(first, source.find_last_not_of(" \t\r\n\v\f") - first + 1);
}

auto Comments::Text::lines(std::string_view source) -> std::vector<std::string_view> {
  std::vector<std::string_view> result;
  std::size_t first = 0;
  while (first < source.size()) {
    const auto newline = source.find('\n', first);
    const auto last = newline == std::string_view::npos ? source.size() : newline;
    auto line = source.substr(first, last - first);
    if (line.ends_with('\r')) {
      line.remove_suffix(1);
    }

    result.push_back(line);
    first = last + 1;
  }

  return result;
}

auto Comments::Text::normalize(std::string_view source) -> std::string {
  std::string result;
  for (auto line : lines(trim(source))) {
    line = trim(line);
    if (line.starts_with("//") || line.starts_with("/*")) {
      line.remove_prefix(2);
    } else if (line.starts_with('#')) {
      line.remove_prefix(1);
    }

    line = trim(line);
    if (line.ends_with("*/")) {
      line.remove_suffix(2);
    }

    if (line.starts_with('*')) {
      line.remove_prefix(1);
    }

    line = trim(line);
    if (!line.empty()) {
      result += result.empty() ? "" : " ";
      result.append(line);
    }
  }

  return result;
}

auto Comments::Text::paragraphs(std::string_view source) -> std::vector<std::string> {
  std::vector<std::string> result;
  std::string current;
  for (const auto line : lines(trim(source))) {
    const auto value = normalize(line);
    if (!value.empty()) {
      current += current.empty() ? "" : " ";
      current += value;
    } else if (!current.empty()) {
      result.push_back(std::move(current));
      current.clear();
    }
  }

  if (!current.empty()) {
    result.push_back(std::move(current));
  }

  return result;
}

auto Comments::Text::lower(std::string_view source) -> std::string {
  std::string result(source);
  for (char& value : result) {
    if ('A' <= value && value <= 'Z') {
      value = char(value - 'A' + 'a');
    }
  }

  return result;
}

auto Comments::Text::words(std::string_view source) -> std::vector<std::string_view> {
  std::vector<std::string_view> result;
  for (const auto& match : Pattern::all(R"([A-Za-z0-9][A-Za-z0-9_+'-]*)", source, false)) {
    result.push_back(match.groups[0]);
  }

  return result;
}

auto Comments::Text::technical(std::string_view source) -> std::size_t {
  return Pattern::all(
             R"(\b(?:ABI|addresses?|alignment|allocation|archive|argument|arrays?|base|)"
             R"(bits?|blocks?|bodies|body|buffer|byte|bytes|cache|callback|capacity|)"
             R"(checksum|compiler|context|composite|content|coordinate|cursor|descriptor|)"
             R"(destination|device|diagnostic|digest|element|extent|field|form|frame|)"
             R"(directory|filename|function|geometry|hash|index|instantiation|interface|)"
             R"(inventory|key|lane|layout|library|loop|mask|memory|metadata|module|)"
             R"(multiplication|nanoseconds?|occurrence|operation|output|padding|path|)"
             R"(payload|pixel|pointer|policy|predictor|provider|record|reference|register|)"
             R"(representation|result|route|row|sample|scanline|schema|segment|selection|)"
             R"(separator|signature|source|storage|stream|stride|symbol|table|thread|)"
             R"(timestamps?|token|value|vector|width|workspace)\b)",
             source)
      .size();
}

auto Comments::Text::license(std::string_view source) -> bool {
  bool copyright = false;
  for (const auto line : lines(source)) {
    const auto value = normalize(line);
    if (value.empty()) {
      continue;
    }

    if (Pattern::has(R"(^Copyright\s*\(c\)(?:\s|$))", value)) {
      copyright = true;
    } else if (!Pattern::full(R"((?:Tetrodotoxin Project|#?\s*[A-Za-z][A-Za-z0-9_.-]*))", value)) {
      return false;
    }
  }

  return copyright;
}
