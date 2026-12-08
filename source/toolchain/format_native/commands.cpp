// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/commands.hpp"

#include "clang/Tooling/ArgumentsAdjusters.h"
#include "clang/Tooling/CompilationDatabase.h"
#include "clang/Tooling/JSONCompilationDatabase.h"
#include "llvm/Support/VirtualFileSystem.h"

#include <filesystem>
#include <memory>
#include <utility>

using namespace Toolchain::FormatNative;

static auto header_arguments(std::vector<std::string>& arguments, std::string& error) -> bool {
  std::vector<std::string> retained;
  for (std::size_t index = 0; index < arguments.size(); ++index) {
    const auto& argument = arguments[index];
    if (argument.starts_with("/Yu") || argument.starts_with("/Yc") || argument.starts_with("/Fp")) {
      if (argument.size() == 3 && index + 1 < arguments.size()) {
        ++index;
      }

      continue;
    }

    llvm::StringRef option(argument);
    option.consume_front("/clang:");
    if (option.starts_with("-include-pch") || option.starts_with("-fmodule-file=") ||
        option.starts_with("-fprebuilt-module-path=") || option == "-fmodules") {
      error = "Header timing requires source includes instead of precompiled headers or modules";
      return false;
    }

    retained.push_back(argument);
  }

  arguments = std::move(retained);
  return true;
}

auto Commands::load(
    const std::string& directory,
    const std::vector<std::string>& files,
    const std::vector<std::string>& extra,
    std::vector<std::vector<std::string>>& commands,
    std::string& error) -> bool {
  std::unique_ptr<clang::tooling::CompilationDatabase> database;
  if (!directory.empty()) {
    const auto path = std::filesystem::absolute(directory) / "compile_commands.json";
    database = clang::tooling::JSONCompilationDatabase::loadFromFile(
        path.string(), error, clang::tooling::JSONCommandLineSyntax::AutoDetect);
    if (!database) {
      return false;
    }

    database =
        clang::tooling::expandResponseFiles(std::move(database), llvm::vfs::getRealFileSystem());
    database = clang::tooling::inferTargetAndDriverMode(std::move(database));
    database = clang::tooling::inferMissingCompileCommands(std::move(database));
  }

  for (const std::string& file : files) {
    std::vector<std::string> arguments;
    if (database) {
      const auto entries = database->getCompileCommands(file);
      if (entries.empty()) {
        error = "No compiler configuration for " + file;
        return false;
      }

      const auto& entry = entries.front();
      arguments = clang::tooling::getClangStripOutputAdjuster()(entry.CommandLine, file);
      arguments = clang::tooling::getClangStripDependencyFileAdjuster()(arguments, file);
      const auto base = std::filesystem::path(entry.Directory);
      std::vector<std::string> retained;
      for (std::size_t index = 1; index < arguments.size(); ++index) {
        const std::string& argument = arguments[index];
        if (argument == "-c" || argument == "/c" || argument == "--") {
          continue;
        }

        const auto candidate = std::filesystem::absolute(base / argument).lexically_normal();
        if (candidate == std::filesystem::path(file).lexically_normal()) {
          continue;
        }

        retained.push_back(argument);
      }

      arguments = std::move(retained);
      // A driver option gives each worker its own relative include base without
      // changing the process directory underneath other workers.
      arguments.push_back("-working-directory=" + entry.Directory);
    } else if (extra.empty()) {
      const auto extension = std::filesystem::path(file).extension();
      if (extension == ".c" || extension == ".h") {
        arguments = {"-std=c17", "-xc"};
      } else {
        arguments = {"-std=c++23", "-xc++"};
      }
    }

    arguments.insert(arguments.end(), extra.begin(), extra.end());
    const auto extension = std::filesystem::path(file).extension();
    if (extension == ".h" || extension == ".hpp") {
      if (!header_arguments(arguments, error)) {
        return false;
      }
    }

    commands.push_back(std::move(arguments));
  }

  return true;
}
