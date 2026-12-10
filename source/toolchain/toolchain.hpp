// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include "toolchain/toolchain.h"

// C++26 placement new expressions still require explicit declarations. Native
// declarations match the pinned libraries so either include order is valid.
// Keeping them here avoids adding <new> to every core container.

#ifdef TOOLCHAIN_WASM

// Pinned Web libc++ groups all four placement operations under this guard.
// Supply the complete group so later standard headers retain their remaining
// declarations without adding incompatible ABI attributes to these functions.

#ifndef _LIBCPP___NEW_PLACEMENT_NEW_DELETE_H
#define _LIBCPP___NEW_PLACEMENT_NEW_DELETE_H

constexpr auto operator new(CppSize, void* address) noexcept -> void* {
  return address;
}

constexpr auto operator new[](CppSize, void* address) noexcept -> void* {
  return address;
}

inline auto operator delete(void*, void*) noexcept -> void {}
inline auto operator delete[](void*, void*) noexcept -> void {}

#endif

#else

auto operator new(CppSize, void*) noexcept -> void*;
auto operator delete(void*, void*) noexcept -> void;

#endif

// Bool fixes boolean storage at one byte while preserving the language's
// boolean expressions. True and False retain that type through deduction.
struct Bool {
  constexpr Bool() : value(false) {}

  constexpr Bool(bool value) : value(value) {}

  constexpr explicit operator bool() const { return value; }

  constexpr auto operator==(Bool rhs) const -> Bool { return value == rhs.value; }

  constexpr auto operator!=(Bool rhs) const -> Bool { return value != rhs.value; }

  constexpr auto operator|(Bool rhs) const -> Bool { return value | rhs.value; }

  constexpr auto operator&(Bool rhs) const -> Bool { return value & rhs.value; }

  constexpr auto operator^(Bool rhs) const -> Bool { return value ^ rhs.value; }

  constexpr auto operator!() const -> Bool { return !value; }

  constexpr auto operator&=(Bool rhs) -> Bool& {
    value &= rhs.value;
    return *this;
  }

  constexpr auto operator|=(Bool rhs) -> Bool& {
    value |= rhs.value;
    return *this;
  }

  constexpr auto sign() const -> S64 { return value ? 1 : -1; }

  U8 value;
};

constexpr Bool True = Bool(true);
constexpr Bool False = Bool(false);

static_assert(sizeof(Bool) == 1);
