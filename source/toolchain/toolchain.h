// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#ifndef TOOLCHAIN_TOOLCHAIN_H

#define TOOLCHAIN_TOOLCHAIN_H

#if defined(_WIN32) && !defined(WIN32_LEAN_AND_MEAN)

#define WIN32_LEAN_AND_MEAN 1

#endif

#include "toolchain/export.h"

// Target macros follow the selected compiler target during native and cross compilation. Source
// implementations use them to select their system edge.

#ifdef __wasm__

#define TOOLCHAIN_WASM

#elif defined(_WIN32)

#define TOOLCHAIN_WINDOWS

#elif defined(__linux__)

#define TOOLCHAIN_LINUX

#endif

// Tetrodotoxin's canonical data model is LP64: bytes are 8 bits, short is 16, int is 32, and long,
// long long and pointers are 64 bits. The fixed-width types below preserve those integer widths
// across native C and C++ ABIs. Count is always U64. CppSize follows the compiler's native size
// type.
//
// Native system calls retain their declared types. Converting a project integer to a narrower
// native type must be explicit at that boundary.
//
// Pointers follow the target architecture: eight bytes on 64-bit systems and four bytes on 32-bit
// systems, including Wasm32 for Godot Web. CppSize follows that native width while Count remains
// U64.
typedef unsigned char U8;
typedef unsigned short int U16;
typedef unsigned long long U64;

typedef signed char S8;
typedef signed short int S16;
typedef signed long long S64;

// LP32 targets use a 16 bit `int` and a 32 bit `long`. Selecting `long` keeps U32 and S32 on the
// fixed ABI width shared by every target.

#ifdef __LP32__

typedef unsigned long U32;
typedef signed long S32;

#else

typedef unsigned int U32;
typedef signed int S32;

#endif

typedef float R32;
typedef double R64;

// A 61 bit encoded size that is passed as a U64 for the C ABI. Valid values span [0, 2^61).
typedef U64 Count;
typedef __SIZE_TYPE__ CppSize;

#endif
