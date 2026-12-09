// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/comments/verdict.hpp"

#include <string_view>

namespace Toolchain::FormatNative::Comments {

// Wording identifies phrases that hide the participant, operation or outcome
// of a comment. Scores retain the reviewed thresholds so a prohibited term
// cannot be cancelled by unrelated technical detail.
class Wording {
 public:
  static auto collect(std::string_view comment, Verdict& verdict) -> void;
};

}  // namespace Toolchain::FormatNative::Comments
