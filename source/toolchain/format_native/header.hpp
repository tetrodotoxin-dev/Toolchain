// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include <string>

namespace Toolchain::FormatNative {

// Header applies the shared project notice to C and C++ sources.
// Other copyright holders require manual review so formatting never discards
// their attribution.
class Header {
 public:
  static auto normalize(const std::string& source, std::string& output) -> bool;
};

}  // namespace Toolchain::FormatNative
