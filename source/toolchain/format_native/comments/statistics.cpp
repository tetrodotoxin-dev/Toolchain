// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/comments/statistics.hpp"

using namespace Toolchain::FormatNative;

auto Comments::Statistics::add(const Verdict& verdict) -> void {
  ++scanned;
  approved += verdict.score < 40;
  warnings += verdict.score >= 40 && verdict.score < 60;
  rejected += verdict.score >= 60;
  total_score += std::size_t(verdict.score);
}

auto Comments::Statistics::merge(const Statistics& other) -> void {
  scanned += other.scanned;
  approved += other.approved;
  warnings += other.warnings;
  rejected += other.rejected;
  total_score += other.total_score;
}

auto Comments::Statistics::mean() const -> double {
  return scanned == 0 ? 0.0 : double(total_score) / double(scanned);
}
