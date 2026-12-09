// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/buffer.hpp"

#include "llvm/Support/Program.h"
#include "toolchain/format_native/commands.hpp"
#include "toolchain/format_native/work.hpp"

#include <filesystem>
#include <iostream>
#include <iterator>
#include <vector>

using namespace Toolchain::FormatNative;

auto Buffer::run(const std::string& root, const Options& options, const Layout& layout) -> int {
  const auto path = (std::filesystem::path(root) / options.input).lexically_normal().string();
  const std::vector<std::string> files(1, path);
  std::vector<std::vector<std::string>> commands;
  std::string error;
  if (!Commands::load(options.database, files, options.compiler_arguments, commands, error)) {
    std::cerr << error << '\n';
    return 2;
  }

  const auto input_mode = llvm::sys::ChangeStdinToBinary();
  const auto output_mode = llvm::sys::ChangeStdoutToBinary();
  if (input_mode || output_mode) {
    std::cerr << path << ": cannot open binary editor streams\n";
    return 2;
  }

  const auto source =
      std::string(std::istreambuf_iterator<char>(std::cin), std::istreambuf_iterator<char>());
  if (std::cin.bad()) {
    std::cerr << path << ": cannot read editor buffer\n";
    return 2;
  }

  const auto result = Work::rewrite(
      path, source, commands.front(), layout, options.header_budget_ms, options.comment_checks,
      false);
  result.report.print();
  if (result.failed) {
    return 2;
  }

  std::cout << result.formatted;
  return result.report.size() == 0 ? 0 : 1;
}
