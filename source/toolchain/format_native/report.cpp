// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/report.hpp"

#include <iostream>
#include <utility>

using namespace Toolchain::FormatNative;

auto Report::add(std::string location, std::string message) -> void {
  findings.push_back(Finding(std::move(location), std::move(message)));
}

auto Report::print() const -> void {
  for (const Finding& finding : findings) {
    std::cerr << finding.location << ": " << finding.message << '\n';
  }
}

auto Report::size() const -> std::size_t {
  return findings.size();
}
