// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include "toolchain/format_native/report.hpp"

#include <string>
#include <string_view>

namespace Toolchain::FormatNative {

// Ownership selects reviewed source exceptions for one repository file.
// The nearest `TETRO.project` supplies its identity. Each exception also checks
// the repository path so another project's file keeps its ordinary policy.
class Ownership {
 public:
  // Explicit construction keeps descriptor reads out of implicit conversions
  // from file names.
  explicit Ownership(const std::string& path);
  auto matches(const char* project, const char* relative) const -> bool;
  auto native_formatter() const -> bool;
  auto allows_cast(std::string_view operation, std::string_view target) const -> bool;
  auto allows_cpp_header(std::string_view name) const -> bool;

  // Zero uses the project budget. A requested limit overrides that default so
  // timing probes apply the same threshold across repositories.
  auto header_budget(unsigned requested) const -> unsigned;
  auto get_relative() const -> const std::string&;
  auto verify(const std::string& path, const std::string& source, Report& report) const -> bool;

 private:
  std::string project;
  std::string relative;
};

}  // namespace Toolchain::FormatNative
