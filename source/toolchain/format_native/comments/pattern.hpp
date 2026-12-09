// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include <string>
#include <string_view>
#include <vector>

namespace Toolchain::FormatNative::Comments {

// Pattern matches the fixed comment rules through PCRE2's JIT compiler.
// Each expression compiles once per process and is shared across workers.
// Pattern sources come from Toolchain's reviewed rules. Each worker reuses its
// own capture storage without locking matches. Offsets refer to the original text.
class Pattern {
 public:
  struct Match {
    std::size_t first = 0;
    std::size_t last = 0;
    std::vector<std::string_view> groups;
  };

  static auto find(
      std::string_view expression,
      std::string_view text,
      Match& match,
      bool insensitive = true) -> bool;
  static auto has(std::string_view expression, std::string_view text, bool insensitive = true)
      -> bool;
  static auto full(std::string_view expression, std::string_view text, bool insensitive = true)
      -> bool;
  static auto all(std::string_view expression, std::string_view text, bool insensitive = true)
      -> std::vector<Match>;
  static auto replace(
      std::string_view expression,
      std::string_view text,
      std::string_view replacement,
      bool insensitive = true) -> std::string;
  static auto escape(std::string_view text) -> std::string;
};

}  // namespace Toolchain::FormatNative::Comments
