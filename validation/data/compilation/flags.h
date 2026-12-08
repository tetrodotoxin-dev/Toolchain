// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#ifndef COMPILATION_FLAGS_H
#define COMPILATION_FLAGS_H

#if PUBLIC_FLAG != 23 || LOCAL_FLAG != 41 || USER_FLAG != 71 || TRANSITIVE_FLAG != 13

#error Compiler configuration was not preserved.

#endif

#ifdef DEPENDENCY_PRIVATE

#error Dependency local defines leaked into the consumer.

#endif

#ifdef __cplusplus

auto configured_value() -> int;

#else

int configured_c_value(void);

#endif

#endif
