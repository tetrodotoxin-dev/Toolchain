// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/selection.hpp"

#include <cstdlib>
#include <filesystem>
#include <set>

using namespace Toolchain::FormatNative;

static auto selected_source(const std::filesystem::path& path) -> bool {
  const auto extension = path.extension();
  return extension == ".cpp" || extension == ".hpp" || extension == ".c" || extension == ".h";
}

static auto generated_directory(const std::filesystem::path& path) -> bool {
  const std::string name = path.filename().string();
  return name.starts_with(".") || name.starts_with("bazel-");
}

auto Selection::workspace(std::string& root, std::string& error) -> bool {
  std::error_code failure;
  const auto current = std::filesystem::current_path(failure);
  if (failure) {
    error = "Cannot resolve the invocation directory: " + failure.message();
    return false;
  }

  const char* workspace = std::getenv("BUILD_WORKSPACE_DIRECTORY");
  const auto path = workspace != nullptr && workspace[0] != 0
                        ? std::filesystem::absolute(std::filesystem::path(workspace), failure)
                        : current;
  if (failure) {
    error = "Cannot resolve the workspace directory: " + failure.message();
    return false;
  }

  root = path.string();
  return true;
}

auto Selection::resolve(
    const std::string& root,
    const std::vector<std::string>& requested,
    std::vector<std::string>& files,
    std::string& error) -> bool {
  std::error_code failure;
  std::vector<std::string> paths;
  if (requested.empty()) {
    for (const char* directory : {"source", "validation", "examples", "tests", "benchmarks"}) {
      const auto path = std::filesystem::path(root) / directory;
      const auto status = std::filesystem::status(path, failure);
      if (status.type() == std::filesystem::file_type::not_found) {
        failure.clear();
        continue;
      }

      if (failure) {
        error = "Cannot inspect source directory: " + path.string() + ": " + failure.message();
        return false;
      }

      if (std::filesystem::is_directory(status)) {
        paths.push_back(path.string());
      }
    }
  } else {
    for (const auto& requested_path : requested) {
      const std::filesystem::path path(requested_path);
      paths.push_back((path.is_absolute() ? path : std::filesystem::path(root) / path).string());
    }
  }

  return gather(root, paths, files, error);
}

auto Selection::gather(
    const std::string& root,
    const std::vector<std::string>& requested,
    std::vector<std::string>& files,
    std::string& error) -> bool {
  std::set<std::string> unique;
  try {
    const auto test_data = std::filesystem::path(root) / "validation" / "data";
    const bool has_test_data = std::filesystem::is_directory(test_data);
    for (const std::string& name : requested) {
      const std::filesystem::path path(name);
      if (std::filesystem::is_symlink(path)) {
        error = "Symbolic links are not writable source inputs: " + name;
        return false;
      }

      if (std::filesystem::is_regular_file(path)) {
        if (!selected_source(path)) {
          error = "Expected a .c, .h, .cpp or .hpp source: " + name;
          return false;
        }

        unique.insert(std::filesystem::absolute(path).lexically_normal().string());
        continue;
      }

      if (!std::filesystem::is_directory(path)) {
        error = "Source path does not exist: " + name;
        return false;
      }

      std::filesystem::recursive_directory_iterator current(path);
      const std::filesystem::recursive_directory_iterator end;
      while (current != end) {
        const std::filesystem::directory_entry entry = *current;
        if (entry.is_symlink()) {
          current.disable_recursion_pending();
        } else if (entry.is_directory()) {
          bool fixture = false;
          if (has_test_data) {

            // Directory identity also recognizes Windows path casing. Fixtures
            // may be malformed, so discovery must stop before reading them.
            fixture = std::filesystem::equivalent(entry.path(), test_data);
          }

          const bool generated = generated_directory(entry.path());
          if (generated || fixture) {
            current.disable_recursion_pending();
          }
        } else {
          const bool regular = entry.is_regular_file();
          const bool selected = selected_source(entry.path());
          if (regular && selected) {
            unique.insert(std::filesystem::absolute(entry.path()).lexically_normal().string());
          }
        }

        ++current;
      }
    }
  } catch (const std::filesystem::filesystem_error& failure) {
    error = failure.what();
    return false;
  }

  files.assign(unique.begin(), unique.end());
  return true;
}
