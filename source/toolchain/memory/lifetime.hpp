// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include "toolchain/toolchain.hpp"

namespace Toolchain::Memory {

// Lifetime begins an object inside storage managed by its caller. The factory
// is consumed exactly once and its result uses guaranteed elision into that
// address.
class Lifetime {
 public:
  template <typename Type, typename Factory>
  __attribute__((always_inline)) static constexpr auto construct(void* address, Factory create)
      -> Type& {
    return *new (address) Type(create());
  }

  template <typename Type>
  __attribute__((always_inline)) static constexpr auto construct(void* address) -> Type& {
    return *new (address) Type();
  }
};

}  // namespace Toolchain::Memory
