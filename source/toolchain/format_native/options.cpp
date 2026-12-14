// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/options.hpp"

#include <algorithm>
#include <charconv>
#include <string_view>
#include <thread>

using namespace Toolchain::FormatNative;

static auto positive(std::string_view source, unsigned& value) -> bool {
  const auto parsed = std::from_chars(source.data(), source.data() + source.size(), value);
  return parsed.ec == std::errc() && parsed.ptr == source.data() + source.size() && value != 0;
}

auto Options::parse(int count, const char* arguments[], Options& output, std::string& error)
    -> bool {
  const unsigned capacity = std::thread::hardware_concurrency();
  output.jobs = std::min(default_jobs, capacity == 0 ? 1u : capacity);

  bool compiler_section = false;
  for (int index = 1; index < count; ++index) {
    const std::string_view argument(arguments[index]);
    if (compiler_section) {
      output.compiler_arguments.emplace_back(argument);
      continue;
    }

    const bool help = argument == "--help" || argument == "-h";
    if (help) {
      output.help = true;
      return true;
    }

    const bool takes_value = argument == "--style" || argument == "--compile-commands" ||
                             argument == "--jobs" || argument == "--header-budget-ms" ||
                             argument == "--export-configuration" || argument == "--stdin";
    if (argument == "--") {
      compiler_section = true;
    } else if (argument == "--all") {
      output.all = true;
    } else if (argument == "--check") {
      output.check = true;
    } else if (argument == "--dry-run") {
      output.dry_run = true;
    } else if (argument == "--no_comment_checks") {
      output.comment_checks = false;
    } else if (takes_value) {
      if (index + 1 == count) {
        error = std::string(argument) + " requires a value";
        return false;
      }

      const std::string_view value(arguments[++index]);
      if (value.empty() || value.starts_with("--")) {
        error = std::string(argument) + " requires a value";
        return false;
      }

      if (argument == "--style") {
        output.configuration = value;
      } else if (argument == "--export-configuration") {
        output.export_configuration = value;
      } else if (argument == "--compile-commands") {
        output.database = value;
      } else if (argument == "--stdin") {
        output.input = value;
      } else {
        unsigned parsed = 0;
        if (!positive(value, parsed)) {
          error = "Expected a positive integer after " + std::string(argument);
          return false;
        }

        if (argument == "--jobs") {
          output.jobs = parsed;
        } else {
          output.header_budget_ms = parsed;
        }
      }
    } else if (argument.starts_with('-')) {
      error = "Unknown option: " + std::string(argument);
      return false;
    } else {
      output.requested.emplace_back(argument);
    }
  }

  if (output.all && !output.requested.empty()) {
    error = "--all selects the complete source set; omit explicit paths";
    return false;
  }

  if (!output.export_configuration.empty() &&
      (output.all || output.check || output.dry_run || !output.requested.empty() ||
       !output.database.empty() || !output.compiler_arguments.empty() || !output.input.empty())) {
    error = "--export-configuration selects one generated output";
    return false;
  }

  if (!output.input.empty() &&
      (output.all || output.check || output.dry_run || !output.requested.empty())) {
    error = "--stdin formats one editor buffer; omit file selections and reporting modes";
    return false;
  }

  return true;
}
