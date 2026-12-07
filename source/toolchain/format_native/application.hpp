// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

namespace Toolchain::FormatNative {

// Application checks and formats the selected source files. Compiler arguments
// after -- let callers use the same configuration as their build.
class Application {
 public:
  static auto run(int count, const char* arguments[]) -> int;
};

}  // namespace Toolchain::FormatNative
