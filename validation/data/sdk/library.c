// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "validation/data/sdk/library.h"

#include "project_detail.h"
#include "validation/data/sdk/private/library_detail.h"
#include "validation/data/sdk/project.h"

#if TOOLCHAIN_TEST_LIBRARY_DETAIL != 1
#error The implementation requires its marked private header.
#endif

#ifndef TOOLCHAIN_TEST_PRIVATE
#error The implementation requires its private definition.
#endif

#ifdef TETRO_TOOLCHAIN_EXPORT
#error A dependency's export flag reached this implementation.
#endif

#if EXPECT_PROJECT_STATIC != defined(TETRO_TOOLCHAIN_STATIC)
#error Dependency declarations must match the selected library linkage.
#endif

C_LINKAGE HIDDEN S32 toolchain_private_entry(S32 value);

// External linkage makes this helper a useful check of the visibility default.
// It participates in the linked implementation with local symbol visibility.
S32 toolchain_c_helper(S32 value) {
  return toolchain_private_entry(toolchain_project_entry(value)) + 1;
}

C_LINKAGE S32 toolchain_c_entry(S32 value) {
  return toolchain_c_helper(value);
}
