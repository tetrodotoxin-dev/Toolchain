// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include "toolchain/format_native/report.hpp"

#include <string>

namespace Toolchain::FormatNative {

// Ownership identifies reviewed source exceptions by project and repository path.
class Ownership {
 public:
  // Explicit construction keeps descriptor reads out of implicit conversions
  // from file names.
  explicit Ownership(const std::string& path);
  auto matches(const char* project, const char* relative) const -> bool;
  auto native_formatter() const -> bool;
  auto get_relative() const -> const std::string&;
  auto verify(const std::string& path, const std::string& source, Report& report) const -> bool;

 private:
  std::string project;
  std::string relative;
};

}  // namespace Toolchain::FormatNative
