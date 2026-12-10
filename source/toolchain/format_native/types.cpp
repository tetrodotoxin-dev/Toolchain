// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/types.hpp"

#include "toolchain/format_native/ownership.hpp"
#include "toolchain/format_native/pch.hpp"

#include <string>
#include <utility>

using namespace Toolchain::FormatNative;

struct NumericName {
  const char* standard;
  const char* project;
  unsigned width;
  bool signed_value;
  bool real = false;
};

static constexpr NumericName names[] = {
  {"int8_t", "S8", 8, true},      {"int16_t", "S16", 16, true},   {"int32_t", "S32", 32, true},
  {"int64_t", "S64", 64, true},   {"uint8_t", "U8", 8, false},    {"uint16_t", "U16", 16, false},
  {"uint32_t", "U32", 32, false}, {"uint64_t", "U64", 64, false}, {"", "R32", 32, false, true},
  {"", "R64", 64, false, true},
};

static auto matches_type(
    clang::QualType type,
    const clang::ASTContext& context,
    const NumericName& name) -> bool {
  const clang::QualType value = type.getCanonicalType();
  if (name.real) {
    return value->isFloatingType() && context.getTypeSize(value) == name.width;
  }

  const bool integer = value->isIntegerType();
  if (!integer) {
    return false;
  }

  if (context.getTypeSize(value) != name.width) {
    return false;
  }

  return name.signed_value ? value->isSignedIntegerType() : value->isUnsignedIntegerType();
}

static auto project_for_builtin(clang::BuiltinType::Kind kind) -> const char* {
  switch (kind) {
  case clang::BuiltinType::SChar:
    return "S8";
  case clang::BuiltinType::UChar:
    return "U8";
  case clang::BuiltinType::Short:
    return "S16";
  case clang::BuiltinType::UShort:
    return "U16";
  case clang::BuiltinType::Int:
    return "S32";
  case clang::BuiltinType::UInt:
    return "U32";
  case clang::BuiltinType::Long:
    return "S64";
  case clang::BuiltinType::ULong:
    return "U64";
  case clang::BuiltinType::LongLong:
    return "S64";
  case clang::BuiltinType::ULongLong:
    return "U64";
  case clang::BuiltinType::Float:
    return "R32";
  case clang::BuiltinType::Double:
    return "R64";
  default:
    return nullptr;
  }
}

static auto flexible_alias(llvm::StringRef name) -> bool {
  const bool native_width = name == "size_t" || name == "ptrdiff_t" || name == "intptr_t" ||
                            name == "uintptr_t" || name == "intmax_t" || name == "uintmax_t";
  if (native_width) {
    return true;
  }

  for (const auto prefix : {"int_least", "uint_least", "int_fast", "uint_fast"}) {
    auto suffix = name;
    if (suffix.consume_front(prefix)) {
      return suffix == "8_t" || suffix == "16_t" || suffix == "32_t" || suffix == "64_t";
    }
  }

  return false;
}

static auto location_of(const clang::SourceManager& sources, clang::SourceLocation location)
    -> std::string {
  const clang::PresumedLoc presumed = sources.getPresumedLoc(location);
  if (!presumed.isValid()) {
    return "<unknown>";
  }

  return std::string(presumed.getFilename()) + ":" + std::to_string(presumed.getLine());
}

auto Types::run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void {
  const auto* use = match.Nodes.getNodeAs<clang::TypeLoc>("integer_use");
  if (use != nullptr) {
    uses.push_back(*use);
  }

  const auto* declaration = match.Nodes.getNodeAs<clang::TypedefNameDecl>("project_integer");
  if (declaration != nullptr) {
    declarations.push_back(declaration);
  }

  const auto* alias = match.Nodes.getNodeAs<clang::TypedefNameDecl>("alias_definition");
  if (alias != nullptr) {
    aliases.push_back(alias);
  }
}

auto Types::collect(
    const std::string& path,
    const std::string& source,
    const clang::ASTContext& context,
    clang::tooling::Replacements& replacements,
    Report& report) const -> void {
  const llvm::StringRef location(path);
  const Ownership owner(path);
  const bool scalar_owner = owner.matches("toolchain", "source/toolchain/toolchain.hpp") ||
                            owner.matches("toolchain", "source/toolchain/toolchain.h");
  if (scalar_owner || owner.native_formatter()) {
    return;
  }

  const clang::SourceManager& sources = context.getSourceManager();
  const clang::LangOptions& language = context.getLangOpts();
  for (const clang::TypeLoc& use : uses) {
    const auto* alias_type = use.getType()->getAs<clang::TypedefType>();
    const auto* builtin_type = use.getType()->getAs<clang::BuiltinType>();
    const bool macro_begin = use.getBeginLoc().isMacroID();
    const bool macro_end = use.getEndLoc().isMacroID();
    if (macro_begin || macro_end) {
      continue;
    }

    const NumericName* mapping = nullptr;
    if (alias_type != nullptr) {
      const clang::TypedefNameDecl* declaration = alias_type->getDecl();
      for (const NumericName& candidate : names) {
        const bool named = declaration->getName() == llvm::StringRef(candidate.standard);
        if (!named) {
          continue;
        }

        const bool compatible = matches_type(use.getType(), context, candidate);
        if (compatible) {
          mapping = &candidate;
          break;
        }

        if (!owner.get_relative().empty()) {
          report.add_once(
              location_of(sources, use.getBeginLoc()),
              "noncanonical numeric type does not have the advertised width; select " +
                  std::string(candidate.project));
        }
      }
    } else if (builtin_type != nullptr) {
      const char* project = project_for_builtin(builtin_type->getKind());
      if (project == nullptr) {
        if (builtin_type->getKind() == clang::BuiltinType::LongDouble &&
            !owner.get_relative().empty()) {
          report.add_once(
              location_of(sources, use.getBeginLoc()),
              "noncanonical numeric type requires a fixed width project type according to the "
              "value contract");
        }

        continue;
      }

      for (const NumericName& candidate : names) {
        if (llvm::StringRef(project) == candidate.project) {
          mapping = &candidate;
          break;
        }
      }
    }

    if (mapping == nullptr) {
      const bool owned = !owner.get_relative().empty();
      const bool flexible =
          alias_type != nullptr && flexible_alias(alias_type->getDecl()->getName());
      if (owned && flexible) {
        report.add_once(
            location_of(sources, use.getBeginLoc()),
            "noncanonical numeric type requires a fixed width project type, Count or CppSize "
            "according to the value contract");
      }

      continue;
    }

    bool available = false;
    bool shadowed = false;
    for (const clang::TypedefNameDecl* candidate : declarations) {
      if (candidate->getName() != llvm::StringRef(mapping->project)) {
        continue;
      }

      if (!candidate->getDeclContext()->isTranslationUnit()) {
        shadowed = true;
        continue;
      }

      const clang::QualType expected = candidate->getUnderlyingType();
      const bool correct_width = matches_type(expected, context, *mapping);
      if (correct_width) {
        available = true;
      }
    }

    const unsigned start = sources.getFileOffset(use.getBeginLoc());
    bool definition = false;
    for (const clang::TypedefNameDecl* alias : aliases) {
      const std::size_t first = sources.getFileOffset(alias->getBeginLoc());
      const std::size_t last = sources.getFileOffset(alias->getEndLoc());
      if (first <= start && start <= last) {
        definition = true;
        break;
      }
    }

    if (definition) {
      continue;
    }

    if (!available || shadowed) {
      if (!owner.get_relative().empty()) {
        report.add_once(
            location_of(sources, use.getBeginLoc()),
            "noncanonical numeric type requires " + std::string(mapping->project) +
                (shadowed ? "; its canonical name is shadowed"
                          : "; its canonical declaration is unavailable or has the wrong width"));
      }

      continue;
    }

    const clang::CharSourceRange range =
        clang::CharSourceRange::getTokenRange(use.getSourceRange());
    const llvm::StringRef spelling = clang::Lexer::getSourceText(range, sources, language);
    const bool empty = spelling.empty();
    const bool block_comment = spelling.contains("/*");
    const bool line_comment = spelling.contains("//");
    if (empty || block_comment || line_comment) {
      continue;
    }

    const unsigned finish = sources.getFileOffset(
        clang::Lexer::getLocForEndOfToken(use.getEndLoc(), 0, sources, language));
    if (finish <= start) {
      continue;
    }

    if (source.compare(start, finish - start, spelling.str()) != 0) {
      continue;
    }

    llvm::Error failure = replacements.add(
        clang::tooling::Replacement(path, start, finish - start, mapping->project));
    if (failure) {
      report.add(
          location_of(sources, use.getBeginLoc()),
          "numeric type rewrite failed: " + llvm::toString(std::move(failure)));
    }
  }
}
