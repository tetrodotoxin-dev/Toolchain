// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/validation/test.hpp"

#ifdef TOOLCHAIN_WINDOWS

#include <winnls.h>

#endif

using namespace Toolchain::Validation;

#ifdef TOOLCHAIN_WINDOWS

static Harness Environment = {.name = "Environment"};

VALIDATION_TEST(Environment, utf8) {
  EXPECT_EQ(U32(GetACP()), U32(65001));
}

#endif
