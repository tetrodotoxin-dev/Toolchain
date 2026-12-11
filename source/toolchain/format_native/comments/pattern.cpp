// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/comments/pattern.hpp"

#include "llvm/ADT/StringRef.h"
#include "llvm/Support/ErrorHandling.h"

#define PCRE2_CODE_UNIT_WIDTH 8
#define PCRE2_STATIC

#include <pcre2.h>

#include <map>
#include <mutex>
#include <utility>

using namespace Toolchain::FormatNative;

// Program owns an expression that every worker can match. JIT compilation finishes before
// publication, so matching leaves the shared program unchanged.
struct Program {
  pcre2_code* code;

  Program(const Program&) = delete;
  auto operator=(const Program&) -> Program& = delete;

  Program(std::string_view expression, bool insensitive) {
    int error = 0;
    PCRE2_SIZE offset = 0;
    const unsigned flags = PCRE2_UTF | PCRE2_UCP | (insensitive ? PCRE2_CASELESS : 0);
    code = pcre2_compile(
        reinterpret_cast<PCRE2_SPTR>(expression.data()), expression.size(), flags, &error, &offset,
        nullptr);
    if (code == nullptr) {
      const auto message = "Invalid comment expression at " + std::to_string(offset) + ": " +
                           std::string(expression);
      llvm::report_fatal_error(llvm::StringRef(message));
    }

    const int optimized = pcre2_jit_compile(code, PCRE2_JIT_COMPLETE);
    if (optimized != 0) {
      llvm::report_fatal_error("Comment JIT compilation failed");
    }
  }

  ~Program() { pcre2_code_free(code); }
};

static auto shared_program(std::string_view expression, bool insensitive) -> const Program& {
  static std::map<std::pair<std::string, bool>, Program> programs;
  static std::mutex mutex;
  const std::lock_guard lock(mutex);
  return programs.try_emplace({std::string(expression), insensitive}, expression, insensitive)
      .first->second;
}

// Matcher gives each worker its own capture storage so simultaneous matches cannot overwrite each
// other's results.
struct Matcher {
  const Program& program;
  pcre2_match_data* data;

  Matcher(const Matcher&) = delete;
  auto operator=(const Matcher&) -> Matcher& = delete;

  Matcher(std::string_view expression, bool insensitive)
      : program(shared_program(expression, insensitive)) {

    data = pcre2_match_data_create_from_pattern(program.code, nullptr);
    if (data == nullptr) {
      llvm::report_fatal_error("Comment capture allocation failed");
    }
  }

  ~Matcher() { pcre2_match_data_free(data); }
};

static auto compiled(std::string_view expression, bool insensitive) -> Matcher& {
  thread_local std::map<std::pair<std::string, bool>, Matcher> expressions;
  return expressions.try_emplace({std::string(expression), insensitive}, expression, insensitive)
      .first->second;
}

static auto match_at(
    Matcher& value,
    std::string_view text,
    std::size_t offset,
    Comments::Pattern::Match* output,
    bool validated = false) -> bool {
  const auto* bytes = text.empty() ? "" : text.data();
  const int result = pcre2_match(
      value.program.code, reinterpret_cast<PCRE2_SPTR>(bytes), text.size(), offset,
      validated ? PCRE2_NO_UTF_CHECK : 0, value.data, nullptr);
  if (result == PCRE2_ERROR_NOMATCH) {
    return false;
  }

  if (result < 0) {
    llvm::report_fatal_error("Comment expression matching failed");
  }

  if (output != nullptr) {
    const auto* ranges = pcre2_get_ovector_pointer(value.data);
    output->first = ranges[0];
    output->last = ranges[1];
    output->groups.clear();

    const auto count = pcre2_get_ovector_count(value.data);
    for (unsigned group = 0; group < count; ++group) {
      const auto first = ranges[group * 2];
      const auto last = ranges[group * 2 + 1];
      output->groups.push_back(
          first == PCRE2_UNSET ? std::string_view() : text.substr(first, last - first));
    }
  }

  return true;
}

auto Comments::Pattern::find(
    std::string_view expression,
    std::string_view text,
    Match& match,
    bool insensitive) -> bool {
  return match_at(compiled(expression, insensitive), text, 0, &match);
}

auto Comments::Pattern::has(std::string_view expression, std::string_view text, bool insensitive)
    -> bool {
  return match_at(compiled(expression, insensitive), text, 0, nullptr);
}

auto Comments::Pattern::full(std::string_view expression, std::string_view text, bool insensitive)
    -> bool {
  return has("\\A(?:" + std::string(expression) + ")\\z", text, insensitive);
}

auto Comments::Pattern::all(std::string_view expression, std::string_view text, bool insensitive)
    -> std::vector<Match> {
  std::vector<Match> matches;
  auto& program = compiled(expression, insensitive);
  std::size_t offset = 0;
  Match match;
  bool validated = false;
  while (offset <= text.size()) {
    const bool found = match_at(program, text, offset, &match, validated);
    if (!found) {
      break;
    }

    // The subject is unchanged between matches, so its first UTF-8 check covers every subsequent
    // offset without rescanning the entire buffer.
    validated = true;
    matches.push_back(match);
    offset = match.last;
    if (match.first == match.last) {
      ++offset;
      while (offset < text.size() && (unsigned(char(text[offset])) & 0xc0) == 0x80) {
        ++offset;
      }
    }
  }

  return matches;
}

auto Comments::Pattern::replace(
    std::string_view expression,
    std::string_view text,
    std::string_view replacement,
    bool insensitive) -> std::string {
  std::string result;
  std::size_t first = 0;
  for (const auto& match : all(expression, text, insensitive)) {
    result.append(text.substr(first, match.first - first));
    result.append(replacement);
    first = match.last;
  }

  result.append(text.substr(first));
  return result;
}

auto Comments::Pattern::escape(std::string_view text) -> std::string {
  std::string result;
  for (const char character : text) {
    if (std::string_view("\\.^$|()[]{}*+?").find(character) != std::string_view::npos) {
      result += '\\';
    }

    result += character;
  }

  return result;
}
