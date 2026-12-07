// # Toolchain
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/layout.hpp"

#include "clang/Format/Format.h"
#include "clang/Tooling/Core/Replacement.h"
#include "llvm/Support/Error.h"

#include <utility>

using namespace Toolchain::FormatNative;

auto Layout::load(
    const std::string& configuration,
    clang::format::FormatStyle& style,
    std::string& error) -> bool {
  auto loaded = clang::format::getStyle("file", configuration, "none");
  if (!loaded) {
    error = llvm::toString(loaded.takeError());
    return false;
  }

  style = std::move(*loaded);
  return true;
}

auto Layout::format(
    const std::string& path,
    const std::string& source,
    const clang::format::FormatStyle& style,
    std::string& formatted,
    std::string& error) -> bool {
  const clang::tooling::Range whole_file(0, source.size());
  const auto replacements =
      clang::format::reformat(style, source, {whole_file}, path);
  auto output = clang::tooling::applyAllReplacements(source, replacements);
  if (!output) {
    error = llvm::toString(output.takeError());
    return false;
  }

  formatted = std::move(*output);
  return true;
}
