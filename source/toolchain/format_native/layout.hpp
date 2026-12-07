// # Toolchain
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include "clang/Format/Format.h"

#include <string>

namespace Toolchain::FormatNative {

// Layout applies one loaded formatting style to every selected source file. A
// failure leaves the original source unchanged.
class Layout {
 public:
  static auto load(
      const std::string& configuration,
      clang::format::FormatStyle& style,
      std::string& error) -> bool;

  static auto format(
      const std::string& path,
      const std::string& source,
      const clang::format::FormatStyle& style,
      std::string& formatted,
      std::string& error) -> bool;
};

}  // namespace Toolchain::FormatNative
