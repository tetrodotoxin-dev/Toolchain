// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include <string>

namespace Toolchain::FormatNative {

// Configuration owns the style shared by source formatting and editor export.
// `TETRO.project` orders dependency includes. Without a descriptor, standalone
// inputs retain the supplied style.
class Configuration {
 public:
  static auto load(
      const std::string& root,
      const std::string& base,
      Configuration& output,
      std::string& error) -> bool;

  // Export requires a project descriptor and keeps the output inside its workspace.
  auto write(const std::string& destination, std::string& error) const -> bool;

  auto get_source() const -> const std::string&;

 private:
  std::string root;
  std::string source;
  bool project = false;
};

}  // namespace Toolchain::FormatNative
