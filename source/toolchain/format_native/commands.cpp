// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/commands.hpp"

#include "clang/Tooling/ArgumentsAdjusters.h"
#include "clang/Tooling/CompilationDatabase.h"
#include "clang/Tooling/JSONCompilationDatabase.h"
#include "llvm/Support/VirtualFileSystem.h"

#include <algorithm>
#include <cstdlib>
#include <filesystem>
#include <memory>
#include <utility>

using namespace Toolchain::FormatNative;

static auto workspace_database(const std::vector<std::string>& files) -> std::string {
  const char* workspace = std::getenv("BUILD_WORKSPACE_DIRECTORY");
  const auto root = workspace == nullptr ? std::filesystem::current_path()
                                         : std::filesystem::canonical(workspace);
  for (const auto& file : files) {
    const auto relative = std::filesystem::weakly_canonical(file).lexically_relative(root);
    const auto first = relative.begin();
    if (first == relative.end() ||
        (*first != "source" && *first != "validation" && *first != "examples" &&
         *first != "tests" && *first != "benchmarks")) {
      return {};
    }
  }

  for (const auto& directory : {root, root / ".bin/bin/_format_commands"}) {
    if (std::filesystem::is_regular_file(directory / "compile_commands.json")) {
      return directory.string();
    }
  }

  return {};
}

static auto source_arguments(std::vector<std::string>& arguments, bool header, std::string& error)
    -> bool {
  std::vector<std::string> prefixes;
  if (header) {
    for (std::size_t index = 0; index < arguments.size(); ++index) {
      const auto& argument = arguments[index];
      if (argument.starts_with("/Yu") || argument.starts_with("/Yc")) {
        const auto name = argument.size() > 3
                              ? argument.substr(3)
                              : (index + 1 < arguments.size() ? arguments[++index] : "");
        if (!name.empty()) {
          prefixes.push_back(std::filesystem::path(name).lexically_normal().generic_string());
        }
      }
    }
  }

  std::vector<std::string> retained;
  for (std::size_t index = 0; index < arguments.size(); ++index) {
    const auto& argument = arguments[index];
    if (argument == "-include-pch") {
      const bool source_prefix = index + 3 < arguments.size() && arguments[index + 2] == "-include";
      if (!source_prefix) {
        error = "Header timing requires source includes instead of precompiled headers or modules";
        return false;
      }

      // Paired source includes replace the build compiler's PCH during CPP
      // analysis. Header analysis excludes that implementation prefix entirely.
      index += header ? 3 : 1;
      continue;
    }

    if (argument.starts_with("/Yu") || argument.starts_with("/Yc") || argument.starts_with("/Fp")) {

      // The build compiler and embedded parser can have incompatible PCHs.
      // CPP analysis keeps forced includes and parses their source instead.
      if (argument.size() == 3 && index + 1 < arguments.size()) {
        ++index;
      }

      continue;
    }

    if (!header) {
      retained.push_back(argument);
      continue;
    }

    if (argument.starts_with("/FI")) {
      const bool separate = argument.size() == 3 && index + 1 < arguments.size();
      const auto name = separate ? arguments[index + 1] : argument.substr(3);
      const auto normalized = std::filesystem::path(name).lexically_normal().generic_string();
      const auto found = std::find(prefixes.begin(), prefixes.end(), normalized);
      if (found != prefixes.end()) {
        if (separate) {
          ++index;
        }

        continue;
      }
    }

    llvm::StringRef option(argument);
    option.consume_front("/clang:");

    const bool pch = option.starts_with("-include-pch");
    const bool module = option.starts_with("-fmodule-file=");
    const bool module_path = option.starts_with("-fprebuilt-module-path=");
    const bool modules = option == "-fmodules";
    if (pch || module || module_path || modules) {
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
  const auto selected = directory.empty() && extra.empty() ? workspace_database(files) : directory;
  if (!selected.empty()) {
    const auto path = std::filesystem::absolute(selected) / "compile_commands.json";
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

      const auto entry = clang::tooling::transferCompileCommand(entries.front(), file);
      arguments = clang::tooling::getClangStripOutputAdjuster()(entry.CommandLine, file);
      arguments = clang::tooling::getClangStripDependencyFileAdjuster()(arguments, file);

      const auto base = std::filesystem::path(entry.Directory);
      std::vector<std::string> retained;
      for (std::size_t index = 1; index < arguments.size(); ++index) {
        const std::string& argument = arguments[index];
        if (argument == "-c" || argument == "/c" || argument == "--") {
          continue;
        }

        if (argument.starts_with("/Fo") || argument.starts_with("/Fd")) {
          if (argument.size() == 3 && index + 1 < arguments.size()) {
            ++index;
          }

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
        arguments = {"-std=c17", extension == ".h" ? "-xc-header" : "-xc"};
      } else {
        arguments = {"-std=c++23", extension == ".hpp" ? "-xc++-header" : "-xc++"};
      }
    }

    arguments.insert(arguments.end(), extra.begin(), extra.end());

    const auto extension = std::filesystem::path(file).extension();
    const bool header = extension == ".h" || extension == ".hpp";
    if (!source_arguments(arguments, header, error)) {
      return false;
    }

    commands.push_back(std::move(arguments));
  }

  return true;
}
