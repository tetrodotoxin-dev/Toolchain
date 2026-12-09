// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include <string>
#include <vector>

namespace Toolchain::FormatNative::Comments {

// Verdict records the evidence behind one comment score. Scores describe
// review signals rather than authorship or proof that a contract is correct.
struct Verdict {
  struct Signal {
    std::string name;
    int points;
  };

  auto add(std::string name, int points, int floor = 0) -> void;
  auto finish() -> void;
  auto decision() const -> const char*;

  std::string path;
  unsigned line = 0;
  int score = 45;
  int minimum_score = 0;
  std::vector<Signal> signals;
};

}  // namespace Toolchain::FormatNative::Comments
