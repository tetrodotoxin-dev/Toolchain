// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/layout.hpp"

#include "clang/Format/Format.h"
#include "clang/Tooling/Core/Replacement.h"
#include "llvm/Support/Error.h"

#include <utility>

using namespace Toolchain::FormatNative;

struct Layout::Style {
  clang::format::FormatStyle value;

  Style(clang::format::FormatStyle input) : value(std::move(input)) {}
};

Layout::Layout() = default;
Layout::~Layout() = default;

auto Layout::load(const std::string& source, Layout& layout, std::string& error) -> bool {
  auto value = clang::format::getChromiumStyle(clang::format::FormatStyle::LK_Cpp);
  const auto failure = clang::format::parseConfiguration(source, &value);
  if (failure) {
    error = "Cannot parse formatting configuration: " + failure.message();
    return false;
  }

  layout.style = std::make_unique<Style>(std::move(value));
  return true;
}

auto Layout::format(
    const std::string& path,
    const std::string& source,
    std::string& formatted,
    std::string& error) const -> bool {
  if (!style) {
    error = "formatting style has not been loaded";
    return false;
  }

  const clang::tooling::Range whole_file(0, static_cast<unsigned>(source.size()));
  const auto includes = clang::format::sortIncludes(style->value, source, {whole_file}, path);
  auto sorted = clang::tooling::applyAllReplacements(source, includes);
  if (!sorted) {
    error = llvm::toString(sorted.takeError());
    return false;
  }

  const clang::tooling::Range sorted_file(0, static_cast<unsigned>(sorted->size()));
  const auto replacements = clang::format::reformat(style->value, *sorted, {sorted_file}, path);
  auto output = clang::tooling::applyAllReplacements(*sorted, replacements);
  if (!output) {
    error = llvm::toString(output.takeError());
    return false;
  }

  formatted = std::move(*output);
  return true;
}
