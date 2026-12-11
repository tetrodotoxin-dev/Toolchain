// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/configuration.hpp"

#include "llvm/ADT/StringExtras.h"
#include "llvm/Support/JSON.h"
#include "llvm/Support/MemoryBuffer.h"
#include "llvm/Support/SourceMgr.h"
#include "llvm/Support/YAMLParser.h"

#include <algorithm>
#include <filesystem>
#include <fstream>
#include <string_view>
#include <vector>

using namespace Toolchain::FormatNative;

static constexpr std::string_view buckets_begin = "# SDK dependency include buckets begin.";
static constexpr std::string_view buckets_end = "# SDK dependency include buckets end.";

static auto normalized(std::string name) -> std::string {
  for (char& character : name) {
    character = character == '-' || character == '.' ? '_' : llvm::toLower(character);
  }

  return name;
}

static auto scalar(llvm::yaml::Node* node) -> std::string {
  llvm::SmallString<128> storage;
  return llvm::cast<llvm::yaml::ScalarNode>(node)->getValue(storage).str();
}

static auto collect_projects(
    llvm::yaml::MappingNode& mapping,
    unsigned depth,
    const std::string& local,
    std::vector<std::string>& projects,
    std::string& error) -> bool {
  for (auto& item : mapping) {
    if (depth != 0) {
      auto* child = llvm::dyn_cast<llvm::yaml::MappingNode>(item.getValue());
      if (child == nullptr) {
        error = "TETRO.project dependencies must contain host, owner and project objects";
        return false;
      }

      if (!collect_projects(*child, depth - 1, local, projects, error)) {
        return false;
      }

      continue;
    }

    const auto project = normalized(scalar(item.getKey()));
    const bool unseen = std::find(projects.begin(), projects.end(), project) == projects.end();
    const bool dependency = project != local && unseen;
    if (dependency) {
      projects.push_back(project);
    }
  }

  return true;
}

static auto load_projects(
    const std::filesystem::path& descriptor,
    std::vector<std::string>& projects,
    std::string& error) -> bool {
  auto bytes = llvm::MemoryBuffer::getFile(descriptor.string());
  if (!bytes) {
    error = "Cannot read TETRO.project: " + bytes.getError().message();
    return false;
  }

  auto value = llvm::json::parse((*bytes)->getBuffer());
  if (!value) {
    error = "Invalid TETRO.project: " + llvm::toString(value.takeError());
    return false;
  }

  const auto* object = value->getAsObject();
  const auto name = object == nullptr ? std::nullopt : object->getString("name");
  if (!name || name->empty() || object->getObject("dependencies") == nullptr) {
    error = "TETRO.project requires a name and a dependencies object";
    return false;
  }

  const auto local = *name == "tetro_toolchain" ? "toolchain" : normalized(name->str());
  if (local != "toolchain") {
    projects.push_back("toolchain");
  }

  // LLVM's JSON object discards declaration order. Its YAML reader also accepts JSON and preserves
  // that order, after the JSON parser has checked the syntax.
  llvm::SourceMgr manager;
  llvm::yaml::Stream stream((*bytes)->getBuffer(), manager);
  auto* mapping = llvm::cast<llvm::yaml::MappingNode>(stream.begin()->getRoot());
  for (auto& item : *mapping) {
    if (scalar(item.getKey()) == "dependencies") {
      auto* dependencies = llvm::dyn_cast<llvm::yaml::MappingNode>(item.getValue());
      if (dependencies == nullptr) {
        error = "TETRO.project requires a dependencies object";
        return false;
      }

      return collect_projects(*dependencies, 2, local, projects, error);
    }
  }

  error = "Cannot read TETRO.project dependency order";
  return false;
}

static auto quoted_project(const std::string& project) -> std::string {
  std::string result;
  for (char character : project) {
    if (std::string_view("()[]{}?*+-|^$\\.&~# \t\n\r\v\f").find(character) !=
        std::string_view::npos) {
      result += '\\';
    }

    // A single quote is escaped separately for the YAML string around the regex.
    result += character;
    if (character == '\'') {
      result += '\'';
    }
  }

  return result;
}

static auto categories(const std::vector<std::string>& projects) -> std::string {
  std::string result(buckets_begin);
  result += "\nIncludeCategories:\n  - Regex:      '^<.*\\.h>'\n    Priority:   1\n";

  unsigned priority = 2;
  for (const auto& project : projects) {
    result += "  - Regex:      '^\"" + quoted_project(project) +
              "/'\n    Priority:   " + std::to_string(priority++) + '\n';
  }

  result += "  - Regex:      '^\".*\"'\n    Priority:   " + std::to_string(priority) +
            "\n  - Regex:      '.*'\n    Priority:   " + std::to_string(priority + 1) + '\n';
  result += buckets_end;
  return result;
}

auto Configuration::load(
    const std::string& root,
    const std::string& base,
    Configuration& output,
    std::string& error) -> bool {
  std::error_code failure;
  const auto workspace = std::filesystem::canonical(root, failure);
  if (failure) {
    error = "Cannot resolve workspace: " + failure.message();
    return false;
  }

  const bool exceptions = std::filesystem::exists(workspace / "toolchain.json", failure);
  if (failure) {
    error = "Cannot inspect toolchain.json: " + failure.message();
    return false;
  }

  if (exceptions) {
    error = "Toolchain source policy owns exceptional project paths. Remove toolchain.json";
    return false;
  }

  const auto path = workspace / base;
  auto bytes = llvm::MemoryBuffer::getFile(path.string());
  if (!bytes) {
    error = "Formatting configuration is unavailable: " + path.string() + ": " +
            bytes.getError().message();
    return false;
  }

  Configuration result;
  result.root = workspace.string();

  const auto input = (*bytes)->getBuffer();
  for (std::size_t index = 0; index < input.size(); ++index) {
    if (input[index] == '\r' && index + 1 < input.size() && input[index + 1] == '\n') {
      continue;
    }

    result.source += input[index];
  }

  const auto descriptor = workspace / "TETRO.project";
  result.project = std::filesystem::exists(descriptor, failure);
  if (failure) {
    error = "Cannot inspect TETRO.project: " + failure.message();
    return false;
  }

  if (result.project) {
    std::vector<std::string> projects;
    if (!load_projects(descriptor, projects, error)) {
      return false;
    }

    const auto begin = result.source.find(buckets_begin);
    const auto end = result.source.find(buckets_end, begin);
    if (begin == std::string::npos || end == std::string::npos) {
      error = "Formatting configuration is missing its SDK dependency include markers";
      return false;
    }

    result.source.replace(begin, end + buckets_end.size() - begin, categories(projects));
  }

  output = std::move(result);
  return true;
}

auto Configuration::write(const std::string& destination, std::string& error) const -> bool {
  if (!project) {
    error = "Configuration export requires TETRO.project";
    return false;
  }

  std::error_code failure;
  const auto output =
      std::filesystem::weakly_canonical(std::filesystem::path(root) / destination, failure);
  if (failure) {
    error = "Cannot resolve configuration output: " + failure.message();
    return false;
  }

  const auto relative = output.lexically_relative(root);
  const bool enclosed = !relative.empty() && relative.is_relative() && *relative.begin() != "..";
  if (!enclosed) {
    error = "Generated configuration path leaves the workspace";
    return false;
  }

  std::filesystem::create_directories(output.parent_path(), failure);
  if (failure) {
    error = "Cannot create configuration directory: " + failure.message();
    return false;
  }

  std::ofstream file(output, std::ios::binary | std::ios::trunc);
  file << source;
  file.close();
  if (!file) {
    error = "Cannot write formatting configuration: " + output.string();
    return false;
  }

  return true;
}

auto Configuration::get_source() const -> const std::string& {
  return source;
}
