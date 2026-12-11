// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include <stdio.h>

#include "toolchain/format_native/ownership.hpp"
#include "toolchain/toolchain.hpp"

// Report the selected budgets so policy tests can vary repository identities and paths without
// depending on the machine's parser speed.
auto main(S32 count, const char* arguments[]) -> S32 {
  for (S32 index = 1; index < count; ++index) {
    const Toolchain::FormatNative::Ownership owner(arguments[index]);
    printf("%u %u\n", owner.header_budget(0), owner.header_budget(1));
  }

  return 0;
}
