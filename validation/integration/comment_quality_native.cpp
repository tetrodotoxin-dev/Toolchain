// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "llvm/Support/JSON.h"
#include "llvm/Support/MemoryBuffer.h"
#include "llvm/Support/raw_ostream.h"
#include "toolchain/format_native/comments/context.hpp"
#include "toolchain/format_native/comments/inspection.hpp"
#include "toolchain/format_native/comments/prose.hpp"
#include "toolchain/toolchain.hpp"

using namespace Toolchain::FormatNative;

static auto serialize(const Comments::Verdict& verdict) -> llvm::json::Value {
  llvm::json::Array signals;
  for (const auto& signal : verdict.signals) {
    signals.push_back(llvm::json::Object{{"name", signal.name}, {"points", signal.points}});
  }

  return llvm::json::Object{
    {"score", verdict.score},
    {"decision", verdict.decision()},
    {"line", verdict.line},
    {"signals", std::move(signals)}};
}

auto main() -> S32 {
  auto input_buffer = llvm::MemoryBuffer::getSTDIN();
  if (!input_buffer) {
    return 2;
  }

  auto remaining = (*input_buffer)->getBuffer();
  while (!remaining.empty()) {
    const auto split = remaining.split('\n');
    const auto line = split.first;
    remaining = split.second;

    auto input = llvm::json::parse(line);
    if (!input) {
      return 2;
    }

    if (input->getAsObject() == nullptr) {
      return 2;
    }

    const auto* object = input->getAsObject();
    if (const auto source = object->getString("source")) {
      const auto path = object->getString("path");
      if (!path) {
        return 2;
      }

      const auto review = Comments::Inspection::collect(path->str(), source->str());
      llvm::json::Array verdicts;
      for (const auto& verdict : review.verdicts) {
        verdicts.push_back(serialize(verdict));
      }

      llvm::outs() << llvm::json::Value(std::move(verdicts)) << '\n';
      continue;
    }

    const auto comment = object->getString("comment");
    if (!comment) {
      return 2;
    }

    if (const auto attached = object->getString("attached")) {
      Comments::Source context;
      context.comment = comment->str();
      context.attached = attached->str();
      context.path = object->getString("path")->str();

      const auto code = object->getString("code");
      llvm::outs() << serialize(Comments::Context::classify(context, code ? code->str() : ""))
                   << '\n';
    } else {
      llvm::outs() << serialize(Comments::Prose::classify(comment->str())) << '\n';
    }
  }

  return 0;
}
