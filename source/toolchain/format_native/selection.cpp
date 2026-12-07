// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/selection.hpp"

#include <filesystem>
#include <set>

using namespace Toolchain::FormatNative;

static auto selected_source(const std::filesystem::path& path) -> bool {
  const auto extension = path.extension();
  return extension == ".cpp" || extension == ".hpp";
}

static auto generated_directory(const std::filesystem::path& path) -> bool {
  const std::string name = path.filename().string();
  return name.starts_with(".") || name.starts_with("bazel-");
}

auto Selection::gather(
    const std::vector<std::string>& requested,
    std::vector<std::string>& files,
    std::string& error) -> bool {
  std::set<std::string> unique;
  try {
    for (const std::string& name : requested) {
      const std::filesystem::path path(name);
      if (std::filesystem::is_symlink(path)) {
        error = "Symbolic links are not writable source inputs: " + name;
        return false;
      }

      if (std::filesystem::is_regular_file(path)) {
        if (!selected_source(path)) {
          error = "Expected a .cpp or .hpp source: " + name;
          return false;
        }

        unique.insert(
            std::filesystem::absolute(path).lexically_normal().string());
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
          if (generated_directory(entry.path())) {
            current.disable_recursion_pending();
          }
        } else {
          const bool regular = entry.is_regular_file();
          const bool selected = selected_source(entry.path());
          if (regular && selected) {
            unique.insert(
                std::filesystem::absolute(entry.path())
                    .lexically_normal()
                    .string());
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
