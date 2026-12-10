// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/ownership.hpp"

#include "llvm/ADT/StringExtras.h"
#include "llvm/Support/JSON.h"
#include "llvm/Support/MemoryBuffer.h"
#include "llvm/Support/SHA256.h"
#include "toolchain/format_native/policy/tokens.hpp"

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

auto Ownership::allows_cpp_header(std::string_view name) const -> bool {
  if (native_formatter()) {
    return true;
  }

  if (matches("toolchain", "validation/integration/lifetime.cpp")) {
    return name == "atomic" || name == "new";
  }

  if (matches("toolchain", "validation/integration/comment_patterns_native.cpp")) {
    return name == "atomic" || name == "barrier" || name == "iostream" || name == "string" ||
           name == "thread" || name == "vector";
  }

  return false;
}

auto Ownership::header_budget(unsigned requested) const -> unsigned {
  if (requested != 0) {
    return requested;
  }

  // Clang's callback interfaces require its full AST declarations. These private
  // headers are reviewed individually so new adapters keep the normal budget.
  static constexpr const char* llvm_headers[] = {
    "source/toolchain/format_native/aliases.hpp",
    "source/toolchain/format_native/callbacks.hpp",
    "source/toolchain/format_native/conditions.hpp",
    "source/toolchain/format_native/directives.hpp",
    "source/toolchain/format_native/forbidden.hpp",
    "source/toolchain/format_native/initializers.hpp",
    "source/toolchain/format_native/memory.hpp",
    "source/toolchain/format_native/paragraphs.hpp",
    "source/toolchain/format_native/pch.hpp",
    "source/toolchain/format_native/returns.hpp",
    "source/toolchain/format_native/structure.hpp",
    "source/toolchain/format_native/types.hpp",
  };

  for (const char* header : llvm_headers) {
    if (matches("toolchain", header)) {
      return 0;
    }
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
    expected = "f7ff797bfa70acf71cdf33b35c15f982834c3f5af9a13b09efb2558c101b09d6";
  } else if (matches("perimortem", "source/perimortem/core/data.hpp")) {
    expected = "febc8d36f3278b7276f6f3e5efe75e1bc29faf74b6909230cb2680a01903e1e5";
  }

  if (expected == nullptr) {
    return true;
  }

  llvm::SHA256 digest;

  // Only code tokens contribute to the reviewed digest, so formatting and
  // comment edits cannot add new builtin operations to the approved boundary.
  const Policy::Tokens tokens(source);
  for (const auto& token : tokens.values) {
    digest.update(std::to_string(token.text.size()));
    digest.update(":");
    digest.update(token.text);
  }

  const auto actual = llvm::toHex(digest.final(), true);
  if (actual == expected) {
    return true;
  }

  report.add(
      path,
      "foundational header code differs from its reviewed SHA-256; source policy review is "
      "required (" +
          actual + ")");
  return false;
}
