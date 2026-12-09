// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/policy/safety.hpp"

#include "toolchain/format_native/ownership.hpp"

using namespace Toolchain::FormatNative;

static auto integer_macro(std::string_view name) -> bool {
  const auto separator = name.rfind('_');
  if (separator == std::string_view::npos) {
    return false;
  }

  const auto suffix = name.substr(separator + 1);
  if (suffix != "MIN" && suffix != "MAX" && suffix != "C") {
    return false;
  }

  auto base = name.substr(0, separator);
  if (base == "SIZE" || base == "PTRDIFF" || base == "SIG_ATOMIC" || base == "WCHAR" ||
      base == "WINT" || base == "INTPTR" || base == "UINTPTR" || base == "INTMAX" ||
      base == "UINTMAX") {
    return true;
  }

  if (base.starts_with('U')) {
    base.remove_prefix(1);
  }

  if (!base.starts_with("INT")) {
    return false;
  }

  base.remove_prefix(3);
  if (base.starts_with("_LEAST")) {
    base.remove_prefix(6);
  } else if (base.starts_with("_FAST")) {
    base.remove_prefix(5);
  }

  return base == "8" || base == "16" || base == "32" || base == "64";
}

auto Policy::Safety::collect(const std::string& path, const Tokens& source, Report& report)
    -> void {
  const Ownership owner(path);
  const bool opaque = owner.matches("toolchain", "source/toolchain/format_native/layout.hpp");
  const auto& tokens = source.values;
  for (std::size_t index = 0; index < tokens.size(); ++index) {
    const auto& token = tokens[index];
    if (token.wide) {
      report.add_once(
          path + ":" + std::to_string(token.line),
          "wide literals are forbidden; use UTF-8 or explicit U16 storage");
      continue;
    }

    if (token.literal) {
      continue;
    }

    const auto name = token.text;
    const bool named_cast = name == "static_cast" || name == "reinterpret_cast" ||
                            name == "const_cast" || name == "dynamic_cast";
    const bool bit_cast = name == "__builtin_bit_cast" ||
                          (name == "std" && index + 2 < tokens.size() &&
                           tokens[index + 1].text == "::" && tokens[index + 2].text == "bit_cast");
    const char* message = nullptr;
    if (name == "friend") {
      message = "friend declaration is forbidden";
    } else if (name == "wchar_t" || name == "WCHAR") {
      message = "wchar_t and its aliases are forbidden; use UTF-8 or explicit U16 storage";
    } else if (name == "mutable") {
      message = "mutable is forbidden; make state changes explicit";
    } else if (
        name == "__builtin_unreachable" ||
        (name == "std" && index + 2 < tokens.size() && tokens[index + 1].text == "::" &&
         tokens[index + 2].text == "unreachable") ||
        (name == "__assume" && index + 3 < tokens.size() && tokens[index + 1].text == "(" &&
         (tokens[index + 2].text == "0" || tokens[index + 2].text == "false") &&
         tokens[index + 3].text == ")")) {
      message =
          "__builtin_unreachable is forbidden, as are std::unreachable and __assume(0); "
          "handle the control flow explicitly";
    } else if (named_cast || bit_cast) {
      std::string_view target;
      const bool simple_target = index + 3 < tokens.size() && tokens[index + 1].text == "<" &&
                                 tokens[index + 3].text == ">";
      if (simple_target) {
        target = tokens[index + 2].text;
      }

      if (!owner.allows_cast(name, target)) {
        message = "named casts use the owning project's reviewed data conversion boundary";
      }
    } else if (integer_macro(name)) {
      message = "standard integer macros require a canonical project expression";
    }

    if (message != nullptr) {
      report.add_once(path + ":" + std::to_string(token.line), message);
    }

    const bool tag = name == "class" || name == "struct" || name == "union" || name == "enum";
    if (!tag || index + 2 >= tokens.size()) {
      continue;
    }

    std::size_t next = index + 1;
    if (name == "enum" && (tokens[next].text == "class" || tokens[next].text == "struct")) {
      ++next;
    }

    const auto type = tokens[next++].text;
    if (name == "enum" && next < tokens.size() && tokens[next].text == ":") {
      while (next < tokens.size() && tokens[next].text != ";" && tokens[next].text != "{") {
        ++next;
      }
    }

    if (next < tokens.size() && tokens[next].text == ";" && !(opaque && type == "Style")) {
      report.add_once(
          path + ":" + std::to_string(token.line),
          "forward declarations are forbidden; include the owning declaration");
    }
  }
}
