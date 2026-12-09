// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/policy/tokens.hpp"
#include "toolchain/format_native/report.hpp"

#include <string>

namespace Toolchain::FormatNative::Policy {

// Headers checks declarations and includes across host configurations.
// A C reader must never encounter C++ declarations in a fusion header.
class Headers {
 public:
  static auto collect(const std::string& path, const Tokens& source, Report& report) -> void;
};

}  // namespace Toolchain::FormatNative::Policy
