// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/application.hpp"

using namespace Toolchain::FormatNative;

auto main(int count, const char* arguments[]) -> int {
  return Application::run(count, arguments);
}
