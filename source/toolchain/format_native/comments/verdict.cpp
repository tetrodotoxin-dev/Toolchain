// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/comments/verdict.hpp"

#include <algorithm>
#include <utility>

using namespace Toolchain::FormatNative;

auto Comments::Verdict::add(std::string name, int points, int floor) -> void {
  signals.push_back({std::move(name), points});
  score += points;
  minimum_score = std::max(minimum_score, floor);
}

auto Comments::Verdict::finish() -> void {
  score = std::max(minimum_score, std::clamp(score, 0, 100));
}

auto Comments::Verdict::decision() const -> const char* {
  return score < 40 ? "Accept" : score < 60 ? "Warn" : "Reject";
}
