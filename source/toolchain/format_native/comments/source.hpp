// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include <string>

namespace Toolchain::FormatNative::Comments {

// Source connects a comment to the declaration or paragraph it explains.
// Line numbers refer to the same source spelling used to extract both fields.
struct Source {
  std::string path;
  unsigned line = 1;
  std::string comment;
  unsigned attached_line = 1;
  std::string attached;
};

}  // namespace Toolchain::FormatNative::Comments
