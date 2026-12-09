// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/comments/source.hpp"
#include "toolchain/format_native/comments/verdict.hpp"

#include <string_view>

namespace Toolchain::FormatNative::Comments {

// Contracts checks whether a primary type explains the public guarantees
// required to use it. Construction, bounds and lifetime policy remain with that
// type so unrelated prose cannot stand in for the missing contract.
class Contracts {
 public:
  static auto collect(
      const Source& source,
      std::string_view name,
      std::string_view comment,
      Verdict& verdict) -> void;
  static auto policy(const Source& source, std::string_view code, Verdict& verdict) -> void;
};

}  // namespace Toolchain::FormatNative::Comments
