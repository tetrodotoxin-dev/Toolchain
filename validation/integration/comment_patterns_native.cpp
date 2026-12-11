// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/comments/pattern.hpp"
#include "toolchain/toolchain.hpp"

#include <atomic>
#include <barrier>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

using namespace Toolchain::FormatNative;

// Every worker starts with the same expressions, then registers its own rule while other workers
// continue reading captures from shared programs.
static auto captures() -> bool {
  constexpr S32 workers = 16;
  std::barrier start(workers);
  std::atomic_bool valid = true;
  std::vector<std::thread> threads;
  for (S32 index = 0; index < workers; ++index) {
    auto worker = [&, index]() {
      const auto identifier = std::to_string(index);
      const auto source = identifier + ": na\xc3\xafve \xce\xbb";
      const auto expression = "^(" + identifier + R"(): ([^:]+)$)";
      start.arrive_and_wait();
      for (S32 iteration = 0; iteration < 256; ++iteration) {
        Comments::Pattern::Match match;
        const bool found = Comments::Pattern::find(R"(^([0-9]+): ([^:]+)$)", source, match);
        const bool captures = found && match.groups.size() == 3 && match.groups[1] == identifier &&
                              match.groups[2] == "na\xc3\xafve \xce\xbb";
        if (!captures) {
          valid = false;
          return;
        }

        const bool own = Comments::Pattern::has(expression, source, false);
        const bool insensitive = Comments::Pattern::has("^ALPHA$", "alpha");
        const bool sensitive = Comments::Pattern::has("^ALPHA$", "alpha", false);
        if (!own || !insensitive || sensitive) {
          valid = false;
          return;
        }

        const auto optional = Comments::Pattern::all(R"(([0-9]+)|([a-z]+))", "12 abc 34");
        if (optional.size() != 3 || optional[0].groups[1] != "12" ||
            !optional[0].groups[2].empty() || !optional[1].groups[1].empty() ||
            optional[1].groups[2] != "abc" || optional[2].groups[1] != "34") {
          valid = false;
          return;
        }

        const auto empty = Comments::Pattern::all("(?=)", "\xc3\xa9Z");
        if (empty.size() != 3 || empty[0].first != 0 || empty[1].first != 2 ||
            empty[2].first != 3) {
          valid = false;
          return;
        }
      }
    };

    threads.emplace_back(worker);
  }

  for (auto& thread : threads) {
    thread.join();
  }

  return valid;
}

auto main() -> S32 {
  if (!captures()) {
    std::cerr << "Concurrent pattern captures differ\n";
    return 1;
  }

  std::cout << "Concurrent captures: 16 workers, 4096 rounds passed.\n";
  return 0;
}
