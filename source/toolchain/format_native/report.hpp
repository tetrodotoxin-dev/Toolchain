// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include <cstddef>
#include <string>
#include <vector>

namespace Toolchain::FormatNative {

// Report collects source findings from one formatting invocation. Each
// finding retains its location for a useful editor diagnostic.
class Report {
 public:
  auto add(std::string location, std::string message) -> void;
  auto print() const -> void;
  auto size() const -> std::size_t;

 private:
  struct Finding {
    std::string location;
    std::string message;
  };

  std::vector<Finding> findings;
};

}  // namespace Toolchain::FormatNative
