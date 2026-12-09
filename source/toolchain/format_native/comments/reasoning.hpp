// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/comments/verdict.hpp"

#include <string_view>

namespace Toolchain::FormatNative::Comments {

// Reasoning records guarantee wording and concrete evidence in a comment.
// Sufficiency checks reuse these observations because penalties and credits
// must use the same interpretation of the text.
struct Reasoning {
  static auto collect(std::string_view comment, bool benefit, Verdict& verdict) -> Reasoning;

  bool causal = false;
  unsigned guarantees = 0;
  bool lifetime = false;
  bool tradeoff = false;
  bool empirical = false;
  bool stated_benefit = false;
  bool test_purpose = false;
  bool identifiers = false;
  std::size_t technical = 0;
  bool checkable = false;
};

}  // namespace Toolchain::FormatNative::Comments
