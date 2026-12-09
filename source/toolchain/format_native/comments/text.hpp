// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#pragma once

#define TOOLCHAIN_PRIVATE_HEADER 1

#include <string>
#include <string_view>
#include <vector>

namespace Toolchain::FormatNative::Comments {

// Text removes comment markers so prose rules apply equally to line and block
// comments. Paragraph boundaries remain visible because type introductions and
// implementation details have different review requirements.
class Text {
 public:
  static auto normalize(std::string_view source) -> std::string;
  static auto paragraphs(std::string_view source) -> std::vector<std::string>;
  static auto lines(std::string_view source) -> std::vector<std::string_view>;
  static auto trim(std::string_view source) -> std::string_view;
  static auto lower(std::string_view source) -> std::string;
  static auto words(std::string_view source) -> std::vector<std::string_view>;
  static auto technical(std::string_view source) -> std::size_t;
  static auto license(std::string_view source) -> bool;
};

}  // namespace Toolchain::FormatNative::Comments
