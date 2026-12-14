// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include "toolchain/toolchain.h"

// C++26 placement new expressions still require explicit declarations. Native declarations match
// the pinned libraries so either include order is valid. Keeping them here avoids adding <new> to
// every core container.

#ifdef TOOLCHAIN_WASM

// Pinned Web libc++ groups all four placement operations under this guard. Supply the complete
// group so later standard headers retain their remaining declarations without adding incompatible
// ABI attributes to these functions.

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

// Count gives sizes and indices their own type so templates can handle them separately from U64. It
// accepts integers and converts to U64 for mixed arithmetic and native indexing. Constants outside
// [0, 2^63) are rejected. Runtime callers keep conversions, arithmetic results and direct writes in
// that range. The public value allows Count to serve as a template argument.
class Count {
 public:
  static const Count max;

  constexpr Count() = default;

  template <typename integer_type>
    requires(__is_integral(integer_type) && sizeof(integer_type) <= sizeof(U64))
  constexpr Count(integer_type source) __attribute__((diagnose_if(
      U64(source) >= limit,
      "Count represents 63 bit unsigned size values and requires an integer in [0, 2^63)",
      "error")))
      : value(U64(source)) {
    if consteval {
      if (value >= limit) {
        __builtin_trap();
      }
    }
  }

  constexpr operator U64() const { return value; }

  template <typename count_type>
    requires(__is_same(count_type, Count))
  constexpr auto operator+(count_type amount) const -> Count {
    return Count(value + amount.value);
  }

  template <typename count_type>
    requires(__is_same(count_type, Count))
  constexpr auto operator-(count_type amount) const -> Count {
    return Count(value - amount.value);
  }

  template <typename count_type>
    requires(__is_same(count_type, Count))
  constexpr auto operator*(count_type factor) const -> Count {
    if consteval {
      if (factor != 0 && value > (limit - 1) / factor.value) {
        __builtin_trap();
      }
    }

    return Count(value * factor.value);
  }

  template <typename count_type>
    requires(__is_same(count_type, Count))
  constexpr auto operator/(count_type divisor) const -> Count {
    return Count(value / divisor.value);
  }

  template <typename count_type>
    requires(__is_same(count_type, Count))
  constexpr auto operator%(count_type divisor) const -> Count {
    return Count(value % divisor.value);
  }

  constexpr auto operator+=(Count amount) -> Count& {
    *this = *this + amount;
    return *this;
  }

  constexpr auto operator-=(Count amount) -> Count& {
    *this = *this - amount;
    return *this;
  }

  constexpr auto operator*=(Count factor) -> Count& {
    *this = *this * factor;
    return *this;
  }

  constexpr auto operator/=(Count divisor) -> Count& {
    *this = *this / divisor;
    return *this;
  }

  constexpr auto operator%=(Count divisor) -> Count& {
    *this = *this % divisor;
    return *this;
  }

  constexpr auto operator++() -> Count& { return *this += 1; }

  constexpr auto operator++(S32) -> Count {
    const Count previous = *this;
    ++*this;
    return previous;
  }

  constexpr auto operator--() -> Count& { return *this -= 1; }

  constexpr auto operator--(S32) -> Count {
    const Count previous = *this;
    --*this;
    return previous;
  }

  U64 value = 0;

 private:
  static constexpr U64 limit = U64(1) << 63;
};

inline constexpr Count Count::max(Count::limit - 1);

static_assert(sizeof(Count) == sizeof(U64));
static_assert(alignof(Count) == alignof(U64));
static_assert(__is_trivially_copyable(Count));

// Bool fixes boolean storage at one byte while preserving the language's boolean expressions. True
// and False retain that type through deduction.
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
