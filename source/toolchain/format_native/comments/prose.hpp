// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/comments/verdict.hpp"

#include <string_view>

namespace Toolchain::FormatNative::Comments {

// Prose scores the wording and reasoning in one comment independently of its
// source location. Context applies the declaration and domain evidence later.
class Prose {
 public:
  static auto classify(std::string_view source) -> Verdict;
};

}  // namespace Toolchain::FormatNative::Comments
