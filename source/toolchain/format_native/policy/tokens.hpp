// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include <string_view>
#include <vector>

namespace Toolchain::FormatNative::Policy {

// Tokens reads source spelling across every preprocessor branch. Literal
// boundaries keep policy checks from interpreting quoted text as code.
class Tokens {
 public:
  struct Token {
    std::string_view text;
    unsigned offset;
    unsigned line;
    bool literal;
    bool wide;
    bool starts_line;
  };

  struct Directive {
    std::string_view kind;
    std::size_t first;
    std::size_t last;
  };

  // Explicit construction keeps source scanning and allocation visible at the call site.
  explicit Tokens(std::string_view source);

  std::vector<Token> values;
  std::vector<Directive> directives;
};

}  // namespace Toolchain::FormatNative::Policy
