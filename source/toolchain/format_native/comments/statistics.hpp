// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/comments/verdict.hpp"

#include <cstddef>

namespace Toolchain::FormatNative::Comments {

// Statistics combines independent comment reviews without retaining their text.
// Accepted comments contribute to the mean even when they produce no finding.
struct Statistics {
  auto add(const Verdict& verdict) -> void;
  auto merge(const Statistics& other) -> void;
  auto mean() const -> double;

  std::size_t scanned = 0;
  std::size_t approved = 0;
  std::size_t warnings = 0;
  std::size_t rejected = 0;
  std::size_t total_score = 0;
};

}  // namespace Toolchain::FormatNative::Comments
