// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/work.hpp"

#include "llvm/Support/Error.h"
#include "llvm/Support/FileSystem.h"
#include "llvm/Support/raw_ostream.h"
#include "toolchain/format_native/analysis.hpp"
#include "toolchain/format_native/comments/inspection.hpp"
#include "toolchain/format_native/header.hpp"
#include "toolchain/format_native/ownership.hpp"

#include <algorithm>
#include <atomic>
#include <fstream>
#include <iterator>
#include <numeric>
#include <thread>
#include <utility>

using namespace Toolchain::FormatNative;

static auto read_file(const std::string& path, std::string& source) -> bool {
  std::ifstream stream(path, std::ios::binary);
  if (!stream) {
    return false;
  }

  source.assign(std::istreambuf_iterator<char>(stream), std::istreambuf_iterator<char>());
  return !stream.bad();
}

static auto write_file(const std::string& path, const std::string& source) -> bool {
  // Keep the original source intact until the complete replacement is ready.
  auto temporary = llvm::sys::fs::TempFile::create(path + ".%%%%%%.tmp");
  if (!temporary) {
    llvm::consumeError(temporary.takeError());
    return false;
  }

  {
    llvm::raw_fd_ostream stream(temporary->FD, false);
    stream.write(source.data(), source.size());
    stream.flush();
    if (stream.has_error()) {
      llvm::consumeError(temporary->discard());
      return false;
    }
  }

  llvm::Error outcome = temporary->keep(path);
  if (outcome) {
    llvm::consumeError(std::move(outcome));
    llvm::consumeError(temporary->discard());
    return false;
  }

  return true;
}

static auto confirm_header(
    const std::string& path,
    const std::string& source,
    const std::vector<std::string>& compiler_arguments,
    bool quiet,
    Work::Result& result) -> void {
  if (result.failed || result.header_budget_ms == 0 ||
      result.header_parse_ms <= result.header_budget_ms) {
    return;
  }

  // A wall clock overrun can come from competing workers. Parse the same input
  // and flags again after the batch finishes before rejecting the header.
  Report confirmation;
  std::string rewritten;
  if (!Analysis::run(
          path, source, compiler_arguments, rewritten, confirmation, result.header_parse_ms,
          quiet)) {
    result.report.add(path, "header timing confirmation failed");
    result.failed = true;
    result.changed = false;
    return;
  }

  if (result.header_parse_ms > result.header_budget_ms) {
    result.report.add(
        path, "header parsing took " + std::to_string(result.header_parse_ms) +
                  " ms, exceeding the " + std::to_string(result.header_budget_ms) +
                  " ms budget; this includes transitive headers");
  }
}

auto Work::rewrite(
    const std::string& path,
    const std::string& source,
    const std::vector<std::string>& compiler_arguments,
    const Layout& layout,
    unsigned header_budget_ms,
    bool comment_checks,
    bool quiet,
    bool defer_timing) -> Result {
  Result result;
  const Ownership owner(path);
  if (!owner.verify(path, source, result.report)) {
    result.failed = true;
    return result;
  }

  std::string headed;
  if (!Header::normalize(source, headed)) {
    result.report.add(path, "copyright header requires manual review");
    result.failed = true;
    return result;
  }

  std::string rewritten;
  result.header_budget_ms = owner.header_budget(header_budget_ms);
  if (!Analysis::run(
          path, headed, compiler_arguments, rewritten, result.report, result.header_parse_ms,
          quiet)) {
    result.report.add(path, "source analysis failed");
    result.failed = true;
    return result;
  }

  std::string formatted;
  std::string error;
  if (!layout.format(path, rewritten, formatted, error)) {
    result.report.add(path, "formatting failed: " + error);
    result.failed = true;
    return result;
  }

  if (comment_checks) {
    const auto reviewed = Comments::Inspection::collect(path, formatted);
    for (const auto& verdict : reviewed.verdicts) {
      result.report.review(verdict);
    }

    for (const auto& issue : reviewed.issues) {
      result.report.add(path + ":" + std::to_string(issue.line), issue.message);
    }
  }

  if (!owner.verify(path, formatted, result.report)) {
    result.failed = true;
    return result;
  }

  result.changed = formatted != source;
  result.formatted = std::move(formatted);
  if (defer_timing) {
    if (result.header_budget_ms != 0 && result.header_parse_ms > result.header_budget_ms) {
      result.timing_source = std::move(headed);
    }
  } else {
    confirm_header(path, headed, compiler_arguments, quiet, result);
  }

  return result;
}

auto Work::run(
    const std::vector<std::string>& files,
    const std::vector<std::vector<std::string>>& compiler_arguments,
    const Layout& layout,
    bool dry_run,
    unsigned jobs,
    unsigned header_budget_ms,
    bool comment_checks,
    bool quiet) -> std::vector<Result> {
  std::vector<Result> results(files.size());
  std::vector<std::size_t> order(files.size());
  std::iota(order.begin(), order.end(), 0);

  // Parse budgeted headers before implementation files so concurrent LLVM work
  // does not inflate their timings. Each group still runs in parallel.
  const auto budgeted = [&](std::size_t index) {
    const auto& path = files[index];
    const bool header = path.ends_with(".hpp") || path.ends_with(".h");
    return header && Ownership(path).header_budget(header_budget_ms) != 0;
  };

  const auto split = std::stable_partition(order.begin(), order.end(), budgeted);
  const std::size_t headers = std::size_t(split - order.begin());

  std::size_t first = 0;
  for (const std::size_t last : {headers, files.size()}) {
    if (first == last) {
      continue;
    }

    std::atomic_size_t next = first;
    const std::size_t workers = std::min(last - first, std::max(std::size_t(jobs), std::size_t(1)));
    auto worker = [&]() {
      while (true) {
        const std::size_t slot = next.fetch_add(1);
        if (slot >= last) {
          return;
        }

        const std::size_t index = order[slot];
        std::string source;
        if (!read_file(files[index], source)) {
          results[index].report.add(files[index], "cannot read source");
          results[index].failed = true;
          continue;
        }

        Result& result = results[index];
        result = rewrite(
            files[index], source, compiler_arguments[index], layout, header_budget_ms,
            comment_checks, quiet, true);
        if (dry_run && result.changed) {
          result.report.add(files[index], "formatting differs");
        }
      }
    };

    std::vector<std::thread> threads;
    threads.reserve(workers);
    for (std::size_t index = 0; index < workers; ++index) {
      threads.emplace_back(worker);
    }

    for (std::thread& thread : threads) {
      thread.join();
    }

    first = last;
  }

  for (std::size_t index = 0; index < results.size(); ++index) {
    confirm_header(
        files[index], results[index].timing_source, compiler_arguments[index], quiet,
        results[index]);
  }

  for (std::size_t index = 0; !dry_run && index < results.size(); ++index) {
    Result& result = results[index];
    if (!result.changed) {
      continue;
    }

    const bool written = write_file(files[index], result.formatted);
    if (!written) {
      result.report.add(files[index], "cannot write formatted source");
      result.failed = true;
      result.changed = false;
    }
  }

  return results;
}
