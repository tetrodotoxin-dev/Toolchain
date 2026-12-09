// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/ownership.hpp"

#include "llvm/ADT/StringExtras.h"
#include "llvm/Support/JSON.h"
#include "llvm/Support/MemoryBuffer.h"
#include "llvm/Support/SHA256.h"

#include <filesystem>

using namespace Toolchain::FormatNative;

Ownership::Ownership(const std::string& path) {
  const auto file = std::filesystem::absolute(path).lexically_normal();
  auto root = file.parent_path();
  while (!root.empty()) {
    const auto descriptor = root / "TETRO.project";
    if (std::filesystem::is_regular_file(descriptor)) {
      auto bytes = llvm::MemoryBuffer::getFile(descriptor.string());
      if (!bytes) {
        return;
      }

      auto value = llvm::json::parse((*bytes)->getBuffer());
      if (!value) {
        llvm::consumeError(value.takeError());
        return;
      }

      const auto* object = value->getAsObject();
      if (object != nullptr) {
        const auto name = object->getString("name");
        if (name) {
          project = name->str();
          relative = file.lexically_relative(root).generic_string();
        }
      }

      return;
    }

    const auto parent = root.parent_path();
    if (parent == root) {
      return;
    }

    root = parent;
  }
}

auto Ownership::matches(const char* name, const char* location) const -> bool {
  return project == name && relative == location;
}

auto Ownership::native_formatter() const -> bool {
  return project == "toolchain" && relative.starts_with("source/toolchain/format_native/");
}

auto Ownership::allows_cast(std::string_view operation, std::string_view target) const -> bool {
  if (matches("perimortem", "source/perimortem/core/data.h") ||
      matches("perimortem", "source/perimortem/core/data.hpp")) {
    return true;
  }

  // Clang's source offsets are unsigned even when string offsets use size_t.
  const bool offsets = operation == "static_cast" && target == "unsigned";
  if (offsets) {
    return matches("toolchain", "source/toolchain/format_native/layout.cpp") ||
           matches("toolchain", "source/toolchain/format_native/directives.cpp");
  }

  // PCRE2 reads the same byte storage through its unsigned character pointer.
  return operation == "reinterpret_cast" && target == "PCRE2_SPTR" &&
         matches("toolchain", "source/toolchain/format_native/comments/pattern.cpp");
}

auto Ownership::header_budget(unsigned requested) const -> unsigned {
  if (requested != 0) {
    return requested;
  }

  // MSVC's STL alone exceeds the ordinary 200 ms budget. The native formatter
  // uses a 350 ms baseline while runtime and SDK headers retain the smaller limit.
  return native_formatter() ? 350 : 200;
}

auto Ownership::get_relative() const -> const std::string& {
  return relative;
}

auto Ownership::verify(const std::string& path, const std::string& source, Report& report) const
    -> bool {
  const char* expected = nullptr;
  if (matches("perimortem", "source/perimortem/core/data.h")) {
    expected = "69344b49cbdc50c44bcaed69b4bf63fb642b1f18fc5a90a2cc4b4b567841fffb";
  } else if (matches("perimortem", "source/perimortem/core/data.hpp")) {
    expected = "45968ff0f51c762ebe6f5c4e26646b25bb0e42a6ca3bec4a57ecc1e50d27a222";
  }

  if (expected == nullptr) {
    return true;
  }

  llvm::SHA256 digest;
  digest.update(source);
  if (llvm::toHex(digest.final(), true) == expected) {
    return true;
  }

  report.add(
      path,
      "foundational header differs from its reviewed SHA-256; source policy review is required");
  return false;
}
