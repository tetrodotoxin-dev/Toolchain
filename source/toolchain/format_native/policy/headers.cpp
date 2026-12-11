// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/policy/headers.hpp"

#include "toolchain/format_native/ownership.hpp"

#include <charconv>

using namespace Toolchain::FormatNative;

// Either preserves branches controlled by project macros. Choosing the host's current value would
// leave the other platform's public declarations unchecked.
enum class Condition { Never, Always, Either };

static auto invert(Condition value) -> Condition {
  if (value == Condition::Either) {
    return value;
  }

  return value == Condition::Always ? Condition::Never : Condition::Always;
}

static auto conjunction(Condition left, Condition right) -> Condition {
  if (left == Condition::Never || right == Condition::Never) {
    return Condition::Never;
  }

  return left == Condition::Always && right == Condition::Always ? Condition::Always
                                                                 : Condition::Either;
}

static auto in_c(
    const std::vector<Policy::Tokens::Token>& tokens,
    std::size_t first,
    std::size_t last) -> Condition {
  if (first == last) {
    return Condition::Either;
  }

  int depth = 0;
  for (std::size_t index = first; index < last; ++index) {
    const auto text = tokens[index].text;
    depth += text == "(";
    depth -= text == ")";
    if (depth == 0 && text == "||") {
      return invert(
          conjunction(invert(in_c(tokens, first, index)), invert(in_c(tokens, index + 1, last))));
    }
  }

  depth = 0;
  for (std::size_t index = first; index < last; ++index) {
    const auto text = tokens[index].text;
    depth += text == "(";
    depth -= text == ")";
    if (depth == 0 && text == "&&") {
      return conjunction(in_c(tokens, first, index), in_c(tokens, index + 1, last));
    }
  }

  if (tokens[first].text == "(") {
    depth = 0;
    for (std::size_t index = first; index < last; ++index) {
      depth += tokens[index].text == "(";
      depth -= tokens[index].text == ")";
      if (depth == 0) {
        return index == last - 1 ? in_c(tokens, first + 1, last - 1) : Condition::Either;
      }
    }
  }

  if (tokens[first].text == "!") {
    if (last - first > 2 && tokens[first + 1].text != "(" && tokens[first + 1].text != "defined") {
      return Condition::Either;
    }

    return invert(in_c(tokens, first + 1, last));
  }

  if (tokens[first].text == "defined") {
    const bool direct = last - first == 2 && tokens[first + 1].text == "__cplusplus";
    const bool enclosed = last - first == 4 && tokens[first + 1].text == "(" &&
                          tokens[first + 2].text == "__cplusplus" && tokens[first + 3].text == ")";
    return direct || enclosed ? Condition::Never : Condition::Either;
  }

  if (last - first == 1) {
    const auto text = tokens[first].text;
    if (text == "__cplusplus" || text == "0") {
      return Condition::Never;
    }

    return text == "1" ? Condition::Always : Condition::Either;
  }

  if (last - first == 3 && tokens[first].text == "__cplusplus") {
    auto spelling = tokens[first + 2].text;
    while (!spelling.empty() && (spelling.back() == 'L' || spelling.back() == 'l' ||
                                 spelling.back() == 'U' || spelling.back() == 'u')) {
      spelling.remove_suffix(1);
    }

    unsigned long long value = 0;
    const auto parsed = std::from_chars(spelling.data(), spelling.data() + spelling.size(), value);
    if (parsed.ec == std::errc() && parsed.ptr == spelling.data() + spelling.size()) {
      const auto operation = tokens[first + 1].text;
      const bool result =
          ((operation == ">=" || operation == "==" || operation == "<=") && value == 0) ||
          ((operation == "<" || operation == "!=" || operation == "<=") && value != 0);
      if (operation == ">=" || operation == "==" || operation == "<=" || operation == "<" ||
          operation == "!=" || operation == ">") {
        return result ? Condition::Always : Condition::Never;
      }
    }
  }

  return Condition::Either;
}

static auto platform(std::string_view name) -> bool {
  return name == "_WIN32" || name == "_WIN64" || name == "__linux__" || name == "__APPLE__" ||
         name == "__EMSCRIPTEN__" || name == "__FreeBSD__" || name == "TOOLCHAIN_WINDOWS" ||
         name == "TOOLCHAIN_LINUX" || name == "TOOLCHAIN_WASM" || name == "TOOLCHAIN_WEB" ||
         name == "PERI_WINDOWS" || name == "PERI_LINUX" || name == "PERI_WASM" ||
         name == "PERI_MACOS" || name == "PERI_FREEBSD";
}

static auto platform_include(std::string_view name) -> bool {
  return name == "windows.h" || name == "windowsx.h" || name == "unistd.h" || name == "poll.h" ||
         name == "dlfcn.h" || name.starts_with("sys/") || name.starts_with("linux/") ||
         name.starts_with("wayland") || name.starts_with("mach/") ||
         name.starts_with("CoreFoundation/") || name.starts_with("emscripten");
}

static auto private_header(const Policy::Tokens& source) -> bool {
  const auto& tokens = source.values;
  const auto& directives = source.directives;
  bool guarded = false;
  std::size_t prefix = 0;
  while (prefix < directives.size() && directives[prefix].kind == "pragma") {
    ++prefix;
  }

  if (directives.size() - prefix >= 2) {
    const auto& first = directives[prefix];
    const auto& second = directives[prefix + 1];
    guarded = first.kind == "ifndef" && second.kind == "define" && first.last - first.first == 3 &&
              second.last - second.first == 3 &&
              tokens[first.first + 2].text == tokens[second.first + 2].text;
  }

  unsigned depth = 0;
  for (const auto& directive : directives) {
    const auto kind = directive.kind;
    if (kind == "include") {
      return false;
    }

    if (kind == "if" || kind == "ifdef" || kind == "ifndef") {
      ++depth;
    } else if (kind == "endif" && depth != 0) {
      --depth;
    } else if (
        kind == "define" && directive.last - directive.first == 4 &&
        tokens[directive.first + 2].text == "TOOLCHAIN_PRIVATE_HEADER" &&
        tokens[directive.first + 3].text == "1" && (depth == 0 || (guarded && depth == 1))) {
      return true;
    }
  }

  return false;
}

auto Policy::Headers::collect(const std::string& path, const Tokens& source, Report& report)
    -> void {
  const bool public_header = path.ends_with(".hpp") && !private_header(source);
  const bool c_header = path.ends_with(".h");
  bool compiler_prelude = false;
  if (path.ends_with("toolchain.hpp")) {
    const Ownership owner(path);
    compiler_prelude = owner.matches("toolchain", "source/toolchain/toolchain.hpp");
  }

  const auto& tokens = source.values;
  struct Branch {
    Condition outer;
    Condition remaining;
  };

  std::vector<Branch> branches;
  Condition visible = Condition::Always;
  bool c_reported = false;
  std::size_t next = 0;
  for (std::size_t index = 0; index < tokens.size(); ++index) {
    if (!c_header) {
      if (next == source.directives.size()) {
        break;
      }

      index = source.directives[next].first;
    }

    if (next < source.directives.size() && index == source.directives[next].first) {
      const auto location = path + ":" + std::to_string(tokens[index].line);
      const auto& directive = source.directives[next++];
      const auto kind = directive.kind;
      const auto first = directive.first + 2;
      const auto last = directive.last;
      const bool conditional = kind == "if" || kind == "ifdef" || kind == "ifndef" ||
                               kind == "elif" || kind == "elifdef" || kind == "elifndef";
      if (conditional) {
        Condition condition = Condition::Either;
        if (kind == "if" || kind == "elif") {
          condition = in_c(tokens, first, last);
        } else if (first < last && tokens[first].text == "__cplusplus") {
          condition = kind == "ifndef" || kind == "elifndef" ? Condition::Always : Condition::Never;
        }

        if (kind == "if" || kind == "ifdef" || kind == "ifndef") {
          branches.push_back(Branch(visible, visible));
        }

        if (!branches.empty()) {
          auto& branch = branches.back();
          visible = conjunction(branch.remaining, condition);
          branch.remaining = conjunction(branch.remaining, invert(condition));
        }

        for (std::size_t current = first; public_header && !compiler_prelude && current < last;
             ++current) {
          if (platform(tokens[current].text)) {
            report.add_once(location, "public headers express one target independent contract");
            break;
          }
        }
      } else if (kind == "else" && !branches.empty()) {
        visible = branches.back().remaining;
        branches.back().remaining = Condition::Never;
      } else if (kind == "endif" && !branches.empty()) {
        visible = branches.back().outer;
        branches.pop_back();
      } else if (kind == "include" && first < last) {
        std::string name;
        const bool angled = tokens[first].text == "<";
        if (angled) {
          for (std::size_t current = first + 1; current < last && tokens[current].text != ">";
               ++current) {
            name.append(tokens[current].text);
          }
        } else if (tokens[first].text.starts_with('"') && tokens[first].text.ends_with('"')) {
          name = tokens[first].text.substr(1, tokens[first].text.size() - 2);
        }

        const bool platform = platform_include(name);
        if (public_header && platform) {
          report.add_once(location, "public headers include target independent SDK contracts");
        }

        if (name == "stdint.h" || name == "inttypes.h" || name == "cstdint" ||
            name == "cinttypes") {
          report.add_once(
              location,
              "Toolchain supplies the canonical integer vocabulary; remove this standard integer "
              "header");
        }
      }

      index = directive.last - 1;
      continue;
    }

    if (c_header && !c_reported && visible != Condition::Never && !tokens[index].literal &&
        (tokens[index].text == "class" || tokens[index].text == "namespace")) {
      report.add_once(
          path + ":" + std::to_string(tokens[index].line),
          "guard C++ namespaces and classes in .h with __cplusplus");
      c_reported = true;
    }
  }
}
