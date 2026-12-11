// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/aliases.hpp"

#include "toolchain/format_native/policy/tokens.hpp"

#include <algorithm>
#include <set>

using namespace Toolchain::FormatNative;

struct AliasEdits {
  const clang::TypedefNameDecl* declaration;
  std::string expanded;
  unsigned first;
  unsigned last;
};

static auto branches(const Policy::Tokens& source, unsigned offset) -> std::vector<std::size_t> {
  std::vector<std::size_t> result;
  for (const auto& directive : source.directives) {
    if (source.values[directive.first].offset >= offset) {
      break;
    }

    const auto kind = directive.kind;
    if (kind == "if" || kind == "ifdef" || kind == "ifndef") {
      result.push_back(directive.first);
    } else if (!result.empty()) {
      if (kind == "elif" || kind == "elifdef" || kind == "elifndef" || kind == "else") {
        result.back() = directive.first;
      } else if (kind == "endif") {
        result.pop_back();
      }
    }
  }

  return result;
}

static auto canonical_name(llvm::StringRef name) -> bool {
  return name == "U8" || name == "U16" || name == "U32" || name == "U64" || name == "S8" ||
         name == "S16" || name == "S32" || name == "S64" || name == "R32" || name == "R64" ||
         name == "Count" || name == "CppSize" || name == "Bool" || name == "int8_t" ||
         name == "int16_t" || name == "int32_t" || name == "int64_t" || name == "uint8_t" ||
         name == "uint16_t" || name == "uint32_t" || name == "uint64_t";
}

auto Aliases::run(const clang::ast_matchers::MatchFinder::MatchResult& match) -> void {
  const auto* declaration = match.Nodes.getNodeAs<clang::TypedefNameDecl>("alias_declaration");
  if (declaration != nullptr) {
    declarations.push_back(declaration);
  }

  const auto* use = match.Nodes.getNodeAs<clang::TypeLoc>("alias_use");
  if (use != nullptr) {
    uses.push_back(*use);
  }
}

auto Aliases::collect(
    const std::string& path,
    const std::string& source,
    const clang::ASTContext& context,
    clang::tooling::Replacements& replacements,
    Report& report) const -> void {
  if (declarations.empty()) {
    return;
  }

  const auto& sources = context.getSourceManager();
  const auto& language = context.getLangOpts();
  std::vector<AliasEdits> targets;
  std::set<unsigned> seen;
  const Policy::Tokens tokens(source);
  for (const clang::TypedefNameDecl* declaration : declarations) {
    const auto* owner = declaration->getDeclContext();
    const bool associated = owner->isRecord() && declaration->getAccess() == clang::AS_public;
    const bool c_contract = path.ends_with(".h") && !owner->isFunctionOrMethod();
    const bool scalar = canonical_name(declaration->getName());
    const auto* alias_template = llvm::dyn_cast<clang::TypeAliasDecl>(declaration);
    const bool generic =
        alias_template != nullptr && alias_template->getDescribedAliasTemplate() != nullptr;
    if (associated || c_contract || scalar || generic) {
      continue;
    }

    const auto location = declaration->getBeginLoc();
    if (!seen.insert(location.getRawEncoding()).second) {
      continue;
    }

    const auto type = declaration->getUnderlyingType();
    const bool complex = type.isConstQualified() || type.isVolatileQualified() ||
                         type->isPointerType() || type->isReferenceType() || type->isArrayType() ||
                         type->isFunctionType() || type->isMemberPointerType() ||
                         type->isDependentType();
    if (location.isMacroID() || complex) {
      report.add(sources.getFilename(location).str(), "alias requires manual review");
      continue;
    }

    const unsigned first = sources.getFileOffset(location);
    auto end = clang::Lexer::findLocationAfterToken(
        declaration->getEndLoc(), clang::tok::semi, sources, language, false);
    if (end.isInvalid()) {
      continue;
    }

    const unsigned last = sources.getFileOffset(end);
    const auto* record = type->getAsTagDecl();
    if (record != nullptr && sources.isWrittenInMainFile(record->getBeginLoc())) {
      const unsigned definition = sources.getFileOffset(record->getBeginLoc());
      if (first <= definition && definition < last) {
        continue;
      }
    }

    const auto spelling = llvm::StringRef(source).slice(first, last);
    if (spelling.contains("//") || spelling.contains("/*")) {
      report.add(sources.getFilename(location).str(), "alias comments require manual review");
      continue;
    }

    const auto scope = branches(tokens, first);
    bool shared = false;
    for (const auto& use : uses) {
      const auto* alias = use.getType()->getAs<clang::TypedefType>();
      const bool matches = alias != nullptr && alias->getDecl() == declaration;
      if (!matches) {
        continue;
      }

      const auto use_location = use.getBeginLoc();
      if (use_location.isMacroID()) {
        continue;
      }

      const auto use_scope = branches(tokens, sources.getFileOffset(use_location));
      const bool nested = use_scope.size() >= scope.size();
      const bool same = nested && std::equal(scope.begin(), scope.end(), use_scope.begin());
      shared |= !same;
    }

    // A shared use needs the alias's type on every host. Expanding it to the current branch's type
    // would change another host's compilation.
    if (shared) {
      report.add(path, "alias crosses a preprocessor branch; expand it at the platform boundary");
      continue;
    }

    auto policy = context.getPrintingPolicy();
    policy.SuppressTagKeyword = true;

    const std::string expanded = clang::TypeName::getFullyQualifiedName(
        type.getDesugaredType(context), context, policy, true);
    targets.push_back({declaration, expanded, first, last});
  }

  clang::tooling::Replacements pending = replacements;
  std::set<std::pair<unsigned, unsigned>> replaced;
  for (const auto& target : targets) {
    for (const clang::TypeLoc& use : uses) {
      const auto* alias = use.getType()->getAs<clang::TypedefType>();
      const bool matches = alias != nullptr && alias->getDecl() == target.declaration;
      if (!matches) {
        continue;
      }

      const auto location = use.getAs<clang::TypedefTypeLoc>();
      if (!location) {
        continue;
      }

      const auto range = location.getSourceRange();
      if (range.getBegin().isMacroID() || range.getEnd().isMacroID()) {
        report.add(path, "alias requires manual review");
        return;
      }

      const unsigned first = sources.getFileOffset(range.getBegin());
      const unsigned last = sources.getFileOffset(
          clang::Lexer::getLocForEndOfToken(range.getEnd(), 0, sources, language));
      const auto erased = [&](const AliasEdits& value) {
        return value.first <= first && last <= value.last;
      };

      if (std::any_of(targets.begin(), targets.end(), erased)) {
        continue;
      }

      // Clang visits typedefs inside qualified names as well as at their uses. Rewriting the same
      // source range twice would create overlapping edits.
      bool covered = false;
      for (const auto& existing : replaced) {
        if (existing.first <= first && last <= existing.second) {
          covered = true;
          break;
        }
      }

      if (covered) {
        continue;
      }

      std::string expanded = target.expanded;
      const auto previous =
          clang::Lexer::findPreviousToken(range.getBegin(), sources, language, false);
      if (previous && previous->is(clang::tok::tilde)) {
        const auto* record = target.declaration->getUnderlyingType()->getAsCXXRecordDecl();
        const bool named = record != nullptr && record->getIdentifier() != nullptr;
        if (!named) {
          report.add(path, "destructor alias requires manual review");
          return;
        }

        // Member lookup finds the record's injected name. Qualified type spellings and tag keywords
        // are invalid immediately after `~`.
        expanded = record->getNameAsString();
      }

      llvm::Error failure =
          pending.add(clang::tooling::Replacement(path, first, last - first, expanded));
      if (failure) {
        report.add(path, "alias rewrite failed: " + llvm::toString(std::move(failure)));
        return;
      }

      replaced.emplace(first, last);
    }

    llvm::Error failure = pending.add(
        clang::tooling::Replacement(path, target.first, target.last - target.first, ""));
    if (failure) {
      report.add(path, "alias rewrite failed: " + llvm::toString(std::move(failure)));
      return;
    }
  }

  replacements = std::move(pending);
}
