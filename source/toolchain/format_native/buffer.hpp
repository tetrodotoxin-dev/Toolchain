// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include "toolchain/format_native/layout.hpp"
#include "toolchain/format_native/options.hpp"

#include <string>

namespace Toolchain::FormatNative {

// Buffer serves unsaved editor text through the same rewrite pipeline as files.
// Standard output contains only replacement text. Diagnostics use standard error.
class Buffer {
 public:
  static auto run(const std::string& root, const Options& options, const Layout& layout) -> int;
};

}  // namespace Toolchain::FormatNative
