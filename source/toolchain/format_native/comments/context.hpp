// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/comments/source.hpp"
#include "toolchain/format_native/comments/verdict.hpp"

#include <string_view>

namespace Toolchain::FormatNative::Comments {

// Context connects prose evidence to its declaration, domain and source
// paragraph. Review signals retain the thresholds used by the Python formatter.
class Context {
 public:
  static auto classify(const Source& source, std::string_view code = {}) -> Verdict;
  static auto primary_name(std::string_view path) -> std::string;
  static auto primary(const Source& source) -> std::string;
  static auto explicit_constructor(const Source& source) -> unsigned;
};

}  // namespace Toolchain::FormatNative::Comments
