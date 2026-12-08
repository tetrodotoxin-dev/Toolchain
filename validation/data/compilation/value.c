// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "validation/data/compilation/flags.h"

#ifdef __cplusplus

#error This source requires C.

#endif

int configured_c_value(void) {
  return PUBLIC_FLAG + LOCAL_FLAG + USER_FLAG;
}
