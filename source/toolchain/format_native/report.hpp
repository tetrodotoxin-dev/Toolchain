// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include "toolchain/format_native/comments/statistics.hpp"

#include <cstddef>
#include <string>
#include <vector>

namespace Toolchain::FormatNative {

// Report collects source findings and comment statistics for one file.
// Accepted comments contribute to statistics without adding a finding.
// Every finding retains its location and severity for editor diagnostics.
class Report {
 public:
  auto add(std::string location, std::string message) -> void;

  // Adds a finding only when its location and message are new, so lexical and
  // AST checks report their shared violation once.
  auto add_once(std::string location, std::string message) -> void;
  auto review(const Comments::Verdict& verdict) -> void;
  auto print() const -> void;
  auto size() const -> std::size_t;
  auto warnings() const -> std::size_t;
  auto comments() const -> const Comments::Statistics&;

 private:
  struct Finding {
    std::string location;
    std::string message;
    bool warning = false;
  };

  std::vector<Finding> findings;
  Comments::Statistics statistics;
};

}  // namespace Toolchain::FormatNative
