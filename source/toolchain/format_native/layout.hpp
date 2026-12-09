// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#include <memory>
#include <string>

namespace Toolchain::FormatNative {

// Layout applies one style to source layout and include ordering. A
// failure leaves the original source unchanged.
class Layout {
 public:
  Layout();
  ~Layout();

  static auto load(const std::string& source, Layout& layout, std::string& error) -> bool;

  auto format(
      const std::string& path,
      const std::string& source,
      std::string& formatted,
      std::string& error) const -> bool;

 private:
  struct Style;
  std::unique_ptr<Style> style;
};

}  // namespace Toolchain::FormatNative
