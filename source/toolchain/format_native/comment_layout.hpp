// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include <string>
#include <string_view>

namespace Toolchain::FormatNative {
// CommentLayout wraps line comments to the configured column limit. It uses lexer offsets so a `//`
// sequence inside a string literal never changes. Blank comment lines end paragraphs.
class CommentLayout {
 public:
  static auto reflow(std::string_view source, unsigned width) -> std::string;
};

}  // namespace Toolchain::FormatNative
