// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#ifndef PERIMORTEM_CORE_DATA_H
#define PERIMORTEM_CORE_DATA_H

#include "toolchain/toolchain.h"

// Data makes C byte operations available without including <string.h>.
// Counts fit CppSize and ranges satisfy the matching C memory operation,
// including for a zero count.

// Copies bytes between ranges that do not overlap.
static inline void* perimortem_data_copy(void* destination, const void* source, Count count) {
  return __builtin_memcpy(destination, source, (CppSize)count);
}

// Moves bytes between ranges that may overlap.
static inline void* perimortem_data_move(void* destination, const void* source, Count count) {
  return __builtin_memmove(destination, source, (CppSize)count);
}

// Writes one byte value across a range.
static inline void* perimortem_data_set(void* destination, U8 value, Count count) {
  return __builtin_memset(destination, value, (CppSize)count);
}

// Reports whether two byte ranges have the same contents.
static inline U8 perimortem_data_compare(const void* left, const void* right, Count count) {
  return __builtin_memcmp(left, right, (CppSize)count) == 0;
}

#endif
