// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include <string>

namespace Toolchain::FormatNative {

// Header keeps the project copyright notice consistent in C++ source files.
// An unfamiliar copyright stays untouched for review.
class Header {
 public:
  static auto normalize(const std::string& source, std::string& output) -> bool;
};

}  // namespace Toolchain::FormatNative
