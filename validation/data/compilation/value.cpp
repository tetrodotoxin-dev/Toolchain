// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "validation/data/compilation/flags.h"

#ifndef __cplusplus

#error This source requires C++.

#endif

auto configured_value() -> int {
  return PUBLIC_FLAG + LOCAL_FLAG + USER_FLAG;
}
