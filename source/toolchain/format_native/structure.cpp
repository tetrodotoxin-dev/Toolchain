// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/structure.hpp"

#include "clang/Lex/PPCallbacks.h"
#include "toolchain/format_native/ownership.hpp"

#include <filesystem>
#include <set>

using namespace Toolchain::FormatNative;

static auto pascal_name(llvm::StringRef source) -> std::string {
  std::string result;
  bool capital = true;
  for (const char character : source) {
    if (character == '_') {
      capital = true;
      continue;
    }

    result +=
        capital && character >= 'a' && character <= 'z' ? char(character - 'a' + 'A') : character;
    capital = character >= '0' && character <= '9';
  }

  return result;
}

static auto compiler_extension(const Ownership& owner, const clang::DeclContext* scope) -> bool {
  const auto* name = llvm::dyn_cast<clang::NamespaceDecl>(scope);
  return name != nullptr && name->isStdNamespace() &&
         owner.matches("toolchain", "source/toolchain/compile/source_location.hpp");
}

// Preamble observes actual directives so strings and comments cannot supply a private marker or
// stand in for an include.
class Preamble : public clang::PPCallbacks {
 public:
  Preamble(
      clang::Preprocessor& processor,
      const std::string& path,
      const std::string& source,
      Report& report)
      : processor(processor), path(path), source(source), report(report), owner(path) {}

  auto MacroDefined(const clang::Token& token, const clang::MacroDirective* directive)
      -> void override {
    const auto& sources = processor.getSourceManager();
    const bool marker = sources.isWrittenInMainFile(token.getLocation()) &&
                        token.getIdentifierInfo()->getName() == "TOOLCHAIN_PRIVATE_HEADER";
    if (!marker) {
      return;
    }

    const auto* macro = directive->getMacroInfo();
    const bool one = !macro->isFunctionLike() && macro->getNumTokens() == 1 &&
                     clang::Lexer::getSpelling(
                         macro->getReplacementToken(0), sources, processor.getLangOpts()) == "1";
    const bool header = path.ends_with(".hpp") || path.ends_with(".h");
    if (!header || !one || included || marked) {
      report.add(
          path, "private headers declare TOOLCHAIN_PRIVATE_HEADER as 1 once before includes");
    }

    marked = true;
  }

  auto MacroUndefined(
      const clang::Token& token,
      const clang::MacroDefinition&,
      const clang::MacroDirective*) -> void override {
    const bool marker = processor.getSourceManager().isWrittenInMainFile(token.getLocation()) &&
                        token.getIdentifierInfo()->getName() == "TOOLCHAIN_PRIVATE_HEADER";
    if (marker) {
      marked = false;
      report.add(path, "private header classification is not redefined or undefined");
    }
  }

  auto PragmaDirective(clang::SourceLocation location, clang::PragmaIntroducerKind)
      -> void override {
    const auto& sources = processor.getSourceManager();
    if (!sources.isWrittenInMainFile(location)) {
      return;
    }

    const unsigned offset = sources.getFileOffset(location);
    const auto first = source.rfind('\n', offset);
    const auto last = source.find('\n', offset);
    auto line =
        llvm::StringRef(source).slice(first == std::string::npos ? 0 : first + 1, last).trim();
    if (line.consume_front("#")) {
      line = line.ltrim();
      if (line.consume_front("pragma")) {
        once = once || line.trim() == "once";
      }
    }
  }

  auto InclusionDirective(
      clang::SourceLocation location,
      const clang::Token&,
      llvm::StringRef file,
      bool angled,
      clang::CharSourceRange,
      clang::OptionalFileEntryRef,
      llvm::StringRef,
      llvm::StringRef,
      const clang::Module*,
      bool,
      clang::SrcMgr::CharacteristicKind) -> void override {
    if (!processor.getSourceManager().isWrittenInMainFile(location)) {
      return;
    }

    const auto own = std::filesystem::path(path).replace_extension(".hpp");
    const bool missing_initial_header =
        !included && path.ends_with(".cpp") && std::filesystem::is_regular_file(own);
    if (missing_initial_header) {
      auto relative =
          std::filesystem::path(owner.get_relative()).replace_extension(".hpp").generic_string();
      if (relative.starts_with("source/")) {
        relative.erase(0, 7);
      }

      const bool different_header = !relative.empty() && (angled || file != relative);
      if (different_header) {
        report.add(path, "implementation begins with its matching header \"" + relative + "\"");
      }
    }

    included = true;

    const bool allowed_cpp_header = owner.allows_cpp_header(file);
    if (angled && !file.ends_with(".h") && !allowed_cpp_header) {
      report.add(path, "system includes use C headers ending in .h");
    }

    const bool platform = file == "windows.h" || file == "windowsx.h" || file == "unistd.h" ||
                          file == "dlfcn.h" || file == "poll.h" || file.starts_with("sys/") ||
                          file.starts_with("linux/") || file.starts_with("emscripten");
    if (path.ends_with(".hpp") && !marked && platform) {
      report.add(path, "public headers include target independent SDK contracts");
    }
  }

  auto EndOfMainFile() -> void override {
    if (path.ends_with(".hpp") && owner.get_relative().starts_with("source/") && !marked && !once) {
      report.add(path, "public C++ headers begin with #pragma once");
    }
  }

 private:
  clang::Preprocessor& processor;
  const std::string& path;
  const std::string& source;
  Report& report;
  Ownership owner;
  bool included = false;
  bool marked = false;
  bool once = false;
};

auto Structure::observe(
    clang::Preprocessor& processor,
    const std::string& path,
    const std::string& source,
    Report& report) -> void {
  processor.addPPCallbacks(std::make_unique<Preamble>(processor, path, source, report));
}

auto Structure::run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void {
  if (const auto* value = match.Nodes.getNodeAs<clang::NamespaceDecl>("structure_namespace")) {
    namespaces.push_back(value);
  }

  if (const auto* value = match.Nodes.getNodeAs<clang::UsingDirectiveDecl>("structure_import")) {
    imports.push_back(value);
  }

  if (const auto* value = match.Nodes.getNodeAs<clang::UsingDecl>("structure_selection")) {
    selections.push_back(value);
  }

  if (const auto* value = match.Nodes.getNodeAs<clang::NamespaceAliasDecl>("structure_shortcut")) {
    shortcuts.push_back(value);
  }

  if (const auto* value = match.Nodes.getNodeAs<clang::TagDecl>("structure_record")) {
    records.push_back(value);
  }

  if (const auto* value = match.Nodes.getNodeAs<clang::FunctionDecl>("structure_function")) {
    functions.push_back(value);
  }
}

auto Structure::collect(
    const std::string& path,
    const clang::ASTContext& context,
    clang::Preprocessor& preprocessor,
    Report& report) const -> void {
  const auto& sources = context.getSourceManager();
  const Ownership owner(path);
  const bool implementation = path.ends_with(".cpp");
  const bool header = path.ends_with(".hpp") || path.ends_with(".h");
  std::set<unsigned> seen;
  const auto finding = [&](clang::SourceLocation location, const std::string& message) {
    if (!seen.insert(location.getRawEncoding()).second) {
      return;
    }

    const auto presumed = sources.getPresumedLoc(location);
    report.add(path + ":" + std::to_string(presumed.getLine()), message);
  };

  const bool source_file = owner.get_relative().starts_with("source/") ||
                           owner.get_relative().starts_with("validation/");
  for (const auto* declaration : imports) {
    if (!source_file) {
      continue;
    }

    const auto name = declaration->getNominatedNamespace()->getQualifiedNameAsString();
    const auto separator = name.find("::");
    if (header || separator == std::string::npos ||
        name.find("::", separator + 2) != std::string::npos) {
      finding(
          declaration->getBeginLoc(),
          header ? "headers express namespace ownership with declarations and qualified names"
                 : "implementation imports use using namespace SDK::Module");
    }
  }

  if (implementation && source_file) {
    for (const auto* declaration : selections) {
      if (!declaration->getDeclContext()->isRecord()) {
        finding(
            declaration->getBeginLoc(),
            "selective imports hide namespace ownership; qualify each use");
      }
    }

    for (const auto* declaration : namespaces) {
      if (!declaration->isNested()) {
        finding(
            declaration->getBeginLoc(),
            "implementation namespace access uses using namespace SDK::Module");
      }
    }
  }

  for (const auto* declaration : shortcuts) {
    if (!source_file) {
      continue;
    }

    finding(
        declaration->getBeginLoc(),
        "namespace aliases hide source ownership; use the owning namespace");
  }

  const auto relative = std::filesystem::path(owner.get_relative());
  if (!path.ends_with(".hpp")) {
    return;
  }

  const auto* marker = preprocessor.getIdentifierInfo("TOOLCHAIN_PRIVATE_HEADER");
  const auto* macro = preprocessor.getMacroDefinition(marker).getMacroInfo();
  const bool private_header =
      macro != nullptr && !macro->isFunctionLike() && macro->getNumTokens() == 1 &&
      sources.isWrittenInMainFile(macro->getDefinitionLoc()) &&
      clang::Lexer::getSpelling(macro->getReplacementToken(0), sources, context.getLangOpts()) ==
          "1";
  std::string expected_namespace;
  const bool owned = owner.get_relative().starts_with("source/");
  if (owned) {
    auto part = relative.begin();
    ++part;
    for (; part != relative.end(); ++part) {
      auto following = part;
      ++following;
      if (following == relative.end()) {
        break;
      }

      expected_namespace += (expected_namespace.empty() ? "" : "::") + pascal_name(part->string());
    }
  }

  const std::string expected_object = pascal_name(relative.stem().string());
  const bool prelude = owner.matches("toolchain", "source/toolchain/toolchain.hpp");
  const bool validation_bytes = owner.matches("toolchain", "source/toolchain/validation/bytes.hpp");
  if (source_file && !prelude) {
    for (const auto* function : functions) {
      const bool implicit = function->isImplicit();
      const bool instantiated = function->isTemplateInstantiation();
      if (implicit || instantiated) {
        continue;
      }

      const auto kind = function->getDeclName().getNameKind();
      if (kind == clang::DeclarationName::CXXLiteralOperatorName) {
        continue;
      }

      const auto* scope = function->getDeclContext();
      if (compiler_extension(owner, scope)) {
        continue;
      }

      if (validation_bytes && kind == clang::DeclarationName::Identifier) {
        const auto name = function->getName();
        const bool conversion = name == "bytes" || name == "convert_cstring";
        if (conversion) {
          continue;
        }
      }

      finding(
          function->getBeginLoc(),
          "C++ headers place functions on their owning type; keep local helpers in .cpp files");
    }
  }

  std::set<const clang::Decl*> families;
  for (const auto* declaration : records) {
    if (!declaration->isThisDeclarationADefinition() || declaration->isImplicit()) {
      continue;
    }

    const auto* scope = declaration->getDeclContext();
    const bool namespace_scope = scope->isNamespace() || scope->isTranslationUnit();
    const bool extension = namespace_scope && compiler_extension(owner, scope);
    if (!namespace_scope || extension) {
      continue;
    }

    const clang::Decl* identity = declaration->getCanonicalDecl();
    const auto* record = llvm::dyn_cast<clang::CXXRecordDecl>(declaration);
    if (record != nullptr) {
      if (const auto* primary = record->getDescribedClassTemplate()) {
        identity = primary->getCanonicalDecl();
      } else if (
          const auto* specialization =
              llvm::dyn_cast<clang::ClassTemplateSpecializationDecl>(record)) {
        identity = specialization->getSpecializedTemplate()->getCanonicalDecl();
      }
    }

    families.insert(identity);

    const bool expected_name = declaration->getName() == expected_object;
    if (owned && !private_header && !prelude && !expected_name) {
      finding(declaration->getBeginLoc(), "public header primary type is " + expected_object);
    }
  }

  if (!private_header && !prelude && families.size() != 1) {
    report.add(
        path, "header must define one type family; found " + std::to_string(families.size()));
  }

  if (!owned || private_header || prelude) {
    return;
  }

  bool found = false;
  bool checked = false;
  for (const auto* declaration : namespaces) {
    bool continued = false;
    for (const auto* member : declaration->decls()) {
      const auto* name = llvm::dyn_cast<clang::NamespaceDecl>(member);
      if (name != nullptr && name->isNested()) {
        continued = true;
        break;
      }
    }

    const bool extension = !continued && compiler_extension(owner, declaration);
    if (continued || extension) {
      continue;
    }

    checked = true;

    const auto name = declaration->getQualifiedNameAsString();
    found = found || name == expected_namespace;
    if (name != expected_namespace) {
      finding(declaration->getBeginLoc(), "public header namespace is " + expected_namespace);
    }
  }

  if (!found && !checked) {
    report.add(path, "public header namespace is " + expected_namespace);
  }
}
