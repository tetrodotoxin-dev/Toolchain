// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include "toolchain/format_native/policy/tokens.hpp"
#include "toolchain/format_native/report.hpp"

#include <string>

namespace Toolchain::FormatNative::Policy {

// Safety enforces spelling rules even when the compiler skips the code.
// AST checks retain responsibility for resolved types and indirect calls.
class Safety {
 public:
  static auto collect(const std::string& path, const Tokens& source, Report& report) -> void;
};

}  // namespace Toolchain::FormatNative::Policy
