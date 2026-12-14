// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/memory.hpp"

#include "clang/Lex/PPCallbacks.h"
#include "toolchain/format_native/ownership.hpp"

#include <set>

using namespace Toolchain::FormatNative;

// The preprocessor resolves macro include names, so indirect spellings of string.h receive the same
// diagnostic as an ordinary include.
class MemoryIncludes : public clang::PPCallbacks {
 public:
  MemoryIncludes(clang::SourceManager& sources, Report& report)
      : sources(sources), report(report) {}

  auto InclusionDirective(
      clang::SourceLocation location,
      const clang::Token&,
      llvm::StringRef file,
      bool,
      clang::CharSourceRange,
      clang::OptionalFileEntryRef,
      llvm::StringRef,
      llvm::StringRef,
      const clang::Module*,
      bool,
      clang::SrcMgr::CharacteristicKind) -> void override {
    const bool string_header = file == "string.h";
    if (string_header && sources.isWrittenInMainFile(location)) {
      const auto presumed = sources.getPresumedLoc(location);
      report.add(
          std::string(presumed.getFilename()) + ":" + std::to_string(presumed.getLine()),
          "<string.h> is forbidden; use Perimortem Data");
    }
  }

 private:
  clang::SourceManager& sources;
  Report& report;
};

auto Memory::observe(clang::Preprocessor& preprocessor, Report& report) -> void {
  preprocessor.addPPCallbacks(
      std::make_unique<MemoryIncludes>(preprocessor.getSourceManager(), report));
}

static auto byte_operation(llvm::StringRef name) -> bool {
  return name == "memcpy" || name == "memmove" || name == "memset" || name == "memcmp" ||
         name == "__builtin_memcpy" || name == "__builtin_memmove" || name == "__builtin_memset" ||
         name == "__builtin_memcmp";
}

static auto allocator(llvm::StringRef name) -> bool {
  return name == "VirtualAlloc" || name == "VirtualFree" || name == "HeapAlloc" ||
         name == "HeapFree" || name == "MapViewOfFile" || name == "UnmapViewOfFile" ||
         name == "aligned_alloc" || name == "calloc" || name == "free" || name == "malloc" ||
         name == "mmap" || name == "mremap" || name == "munmap" || name == "posix_memalign" ||
         name == "realloc";
}

static auto allowed_allocator(const Ownership& owner, llvm::StringRef name) -> bool {
  if (owner.matches("toolchain", "source/toolchain/compile/allocation.hpp")) {
    return true;
  }

  if (owner.matches("perimortem", "source/perimortem/memory/allocator/bibliotheca.cpp")) {
    return name == "aligned_alloc" || name == "free" || name == "VirtualAlloc" ||
           name == "VirtualFree" || name == "mmap" || name == "munmap";
  }

  if (owner.matches("perimortem", "source/perimortem/memory/allocator/global.cpp") ||
      owner.matches("ttx", "validation/providers/retention/provider.c")) {
    return name == "malloc" || name == "free";
  }

  return false;
}

auto Memory::run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void {
  const auto* reference = match.Nodes.getNodeAs<clang::DeclRefExpr>("memory_reference");
  if (reference != nullptr) {
    references.push_back(reference);
  }

  const auto* expression = match.Nodes.getNodeAs<clang::Expr>("memory_allocation");
  if (expression != nullptr) {
    allocations.push_back(expression);
  }
}

auto Memory::collect(const std::string& path, const clang::ASTContext& context, Report& report)
    const -> void {
  const Ownership owner(path);
  if (owner.native_formatter()) {
    return;
  }

  const auto& sources = context.getSourceManager();
  std::set<unsigned> seen;
  const auto finding = [&](clang::SourceLocation location, const char* message) {
    location = sources.getExpansionLoc(location);
    if (!seen.insert(location.getRawEncoding()).second) {
      return;
    }

    const auto presumed = sources.getPresumedLoc(location);
    report.add(
        std::string(presumed.getFilename()) + ":" + std::to_string(presumed.getLine()), message);
  };

  for (const auto* reference : references) {
    const auto* function = llvm::dyn_cast<clang::FunctionDecl>(reference->getDecl());
    if (function == nullptr) {
      continue;
    }

    const bool named = function->getIdentifier() != nullptr;
    const bool method = llvm::isa<clang::CXXMethodDecl>(function);
    if (!named || method) {
      continue;
    }

    const auto name = function->getName();
    if (byte_operation(name)) {
      const bool builtin = name.starts_with("__builtin_");
      const bool data_owner = owner.matches("perimortem", "source/perimortem/core/data.h") ||
                              owner.matches("perimortem", "source/perimortem/core/data.hpp");
      if (builtin && data_owner) {
        continue;
      }

      finding(reference->getBeginLoc(), "raw byte operations belong in Perimortem Data");
    } else if (allocator(name)) {
      if (!allowed_allocator(owner, name)) {
        finding(reference->getBeginLoc(), "raw allocation belongs in a reviewed allocator");
      }
    }
  }

  for (const auto* expression : allocations) {
    const auto* allocation = llvm::dyn_cast<clang::CXXNewExpr>(expression);
    const bool placement = allocation != nullptr && allocation->getNumPlacementArgs() != 0;
    if (owner.matches("toolchain", "source/toolchain/compile/allocation.hpp") ||
        (placement && owner.matches("toolchain", "source/toolchain/memory/lifetime.hpp"))) {
      continue;
    }

    finding(expression->getBeginLoc(), "raw allocation belongs in a reviewed allocator");
  }
}
