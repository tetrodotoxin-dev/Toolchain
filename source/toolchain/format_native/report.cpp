// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/report.hpp"

#include <iostream>
#include <utility>

using namespace Toolchain::FormatNative;

auto Report::add(std::string location, std::string message) -> void {
  findings.push_back(Finding(std::move(location), std::move(message)));
}

auto Report::add_once(std::string location, std::string message) -> void {
  for (const auto& finding : findings) {
    if (finding.location == location && finding.message == message) {
      return;
    }
  }

  add(std::move(location), std::move(message));
}

auto Report::review(const Comments::Verdict& verdict) -> void {
  statistics.add(verdict);
  if (verdict.score < 40) {
    return;
  }

  std::string signals;
  for (const auto& signal : verdict.signals) {
    if (signal.points > 0) {
      signals += signals.empty() ? "" : ", ";
      signals += signal.name;
    }
  }

  const auto location = verdict.path + ":" + std::to_string(verdict.line);
  const auto message = "comment quality " + std::string(verdict.decision()) + " (" +
                       std::to_string(verdict.score) +
                       "/100): " + (signals.empty() ? "baseline requires review" : signals);
  findings.push_back({location, message, verdict.score < 60});
}

auto Report::print() const -> void {
  for (const Finding& finding : findings) {
    std::cerr << finding.location << ": " << (finding.warning ? "warning: " : "") << finding.message
              << '\n';
  }
}

auto Report::size() const -> std::size_t {
  return findings.size();
}

auto Report::warnings() const -> std::size_t {
  std::size_t count = 0;
  for (const auto& finding : findings) {
    count += finding.warning;
  }

  return count;
}

auto Report::comments() const -> const Comments::Statistics& {
  return statistics;
}
