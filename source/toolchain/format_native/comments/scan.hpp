// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/comments/source.hpp"

#include <string_view>
#include <vector>

namespace Toolchain::FormatNative::Comments {

// Scan attaches comments to source paragraphs using Clang's raw tokens.
// It inspects inactive branches too, and masks literals so braces in strings
// cannot change which declaration a comment describes.
class Scan {
 public:
  struct Result {
    std::string code;
    std::vector<Source> comments;
  };

  static auto collect(std::string_view path, std::string_view source) -> Result;
};

}  // namespace Toolchain::FormatNative::Comments
