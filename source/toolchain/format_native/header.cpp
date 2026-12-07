// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/header.hpp"

#include <string_view>

using namespace Toolchain::FormatNative;

static constexpr std::string_view project_header =
    "// Tetrodotoxin Project\n"
    "// Copyright (c) 2023-present Matt Kaes and contributors\n";
static constexpr std::string_view copyright_line =
    "// Copyright (c) 2023-present Matt Kaes and contributors";

auto Header::normalize(const std::string& source, std::string& output) -> bool {
  if (source.starts_with(project_header)) {
    output = source;
    return true;
  }

  const std::size_t first_end = source.find('\n');
  const std::size_t second_end = first_end == std::string::npos
                                     ? std::string::npos
                                     : source.find('\n', first_end + 1);
  std::string_view first(
      source.data(),
      first_end == std::string::npos ? source.size() : first_end);
  std::string_view second =
      first_end == std::string::npos
          ? std::string_view()
          : std::string_view(
                source.data() + first_end + 1,
                (second_end == std::string::npos ? source.size() : second_end) -
                    first_end - 1);
  if (first.ends_with('\r')) {
    first.remove_suffix(1);
  }

  if (second.ends_with('\r')) {
    second.remove_suffix(1);
  }

  const bool project = first == "// Tetrodotoxin Project";
  const bool prior_project = first.starts_with("// # ");
  const bool original_copyright = first == copyright_line;
  const bool other_copyright = first.starts_with("// Copyright");
  const bool matching_copyright = second == copyright_line;
  const bool second_copyright = second.starts_with("// Copyright");

  if (project && matching_copyright) {
    const std::size_t remainder =
        second_end == std::string::npos ? source.size() : second_end + 1;
    output = std::string(project_header) + source.substr(remainder);
    return true;
  }

  if (project && second_copyright) {
    return false;
  }

  if (project) {
    const std::size_t remainder =
        first_end == std::string::npos ? source.size() : first_end + 1;
    output = std::string(project_header) + source.substr(remainder);
    return true;
  }

  if (prior_project && matching_copyright) {
    const std::size_t remainder =
        second_end == std::string::npos ? source.size() : second_end + 1;
    output = std::string(project_header) + source.substr(remainder);
    return true;
  }

  if (original_copyright) {
    const std::size_t remainder =
        first_end == std::string::npos ? source.size() : first_end + 1;
    output = std::string(project_header) + source.substr(remainder);
    return true;
  }

  if (other_copyright || (prior_project && second_copyright)) {
    return false;
  }

  output = std::string(project_header) + "\n" + source;
  return true;
}
