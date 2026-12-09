// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/comments/reasoning.hpp"

#include "toolchain/format_native/comments/pattern.hpp"
#include "toolchain/format_native/comments/text.hpp"

#include <algorithm>

using namespace Toolchain::FormatNative;

auto Comments::Reasoning::collect(std::string_view comment, bool benefit, Verdict& verdict)
    -> Reasoning {
  Reasoning result;
  result.causal = Pattern::has(
      R"(\b(?:because|since|so that|so|therefore|otherwise|rather than|instead of|)"
      R"(before|after|until|unless|while|without|even when|in order to|prevents?|)"
      R"(avoids?|lets?|makes|means?|now that|useful for|to aid|would)\b|)"
      R"(\bmake\b[^.!?]{0,60}\b(?:exact|error)\b|\bkeeps?\b[^.!?]{0,60}\b(?:from|)"
      R"(independent)\b)",
      comment);
  if (result.causal) {
    verdict.add("causal account", -14);
  }

  result.guarantees =
      unsigned(Pattern::all(
                   R"(\b(?:must|cannot|never|exactly|invalid|unavailable|unsupported|)"
                   R"(undefined behavior|guaranteed|requires?|required|only if|(?:is|are|was|were|)"
                   R"(does|do|will) not|(?:isn|aren|wasn|weren|doesn|don|won|can)['’]t|)"
                   R"(can overlap|only (?:way|when|while|after|before)|only that|no such|fails?|)"
                   R"(refus(?:e|es|ed|ing)|reject(?:s|ed|ing)?)\b)",
                   comment)
                   .size());
  if (result.guarantees != 0) {
    verdict.add("direct guarantees", -std::min(24, int(result.guarantees) * 6));
  }

  result.lifetime = Pattern::has(
      R"(\b(?:preserv(?:e|es|ed|ing)|retain(?:s|ed|ing)?|borrow(?:s|ed|ing)?|)"
      R"(release(?:s|d|ing)?|lifetime|ownership|caller|callee|synchronous)\b)",
      comment);
  if (result.lifetime) {
    verdict.add("lifetime relation", -6);
  }

  result.tradeoff = Pattern::has(
      R"(\b(?:tradeoff|downside|cost|overhead|faster|slower|worse|benchmark(?:ed|s|)"
      R"(ing)?|measur(?:e|es|ed|ing)|in testing|fallback|speed\s+(?:versus|)"
      R"(vs\.?)\s+size)\b)",
      comment);
  if (result.tradeoff) {
    verdict.add("tradeoff or evidence", -16);
  }

  result.empirical = Pattern::has(
      R"(\b(?:in testing|we measured|measurements? showed|observed in|in practice|seems? to)\b)",
      comment);
  if (result.empirical) {
    verdict.add("empirical voice", -12);
  }

  result.stated_benefit = Pattern::has(R"(\bhelps? (?:avoid|reduce|save)\b)", comment);
  if (result.stated_benefit) {
    verdict.add("stated benefit", -5);
  }

  result.test_purpose = Pattern::has(
      R"(\b(?:this|that|test|fixture|case|validation)\s+(?:catches|checks|exercises|)"
      R"(exposes)\b|\bthen exercises\b|\bexercises?\s+(?:the\s+)?(?:boundary|case|)"
      R"(failure|path)\b)",
      comment);
  if (result.test_purpose) {
    verdict.add("test purpose", -10);
  }

  const bool default_rule = Pattern::has(R"(\bby default\b)", comment);
  const bool override_rule = Pattern::has(R"(\bbut\b)", comment);
  if (default_rule && override_rule) {
    verdict.add("default and override", -8);
  }

  result.identifiers = Pattern::has(
      R"(`[^`]+`|\b[A-Z][A-Za-z0-9]*[A-Z][A-Za-z0-9]*\b|)"
      R"(\b[A-Za-z_][A-Za-z0-9_]*::[A-Za-z_:0-9]*|\b[A-Za-z]+\+\+\b|)"
      R"(\b0x[0-9A-Fa-f]+\b)",
      comment, false);
  if (result.identifiers) {
    verdict.add("local identifiers", -10);
  }

  result.technical = Text::technical(comment);
  if (result.technical >= 2) {
    verdict.add("concrete mechanism", -10);
  }

  const bool grounded =
      benefit && result.guarantees != 0 && result.identifiers && result.technical >= 2;
  if (benefit && !grounded) {
    verdict.add("generic benefit", 8);
  }

  if (Pattern::has(
          R"(\bif\s+(?:the\s+)?(?:caller|consumer|provider|operation|binding|bind|)"
          R"(API)\b[^.]{0,100}\b(?:cannot|does not|fails?|refuses?|rejects?)\b)",
          comment)) {
    verdict.add("conditional boundary", -13);
  }

  result.checkable = Pattern::has(
      R"(\b(?:RFC\s*\d+|AVX\d*|CUDA|Vulkan|C\+\+\d*|System V|Win32|Wayland|MathML|)"
      R"(KaTeX|TextMate)\b|\b\d+(?:\.\d+)?\b)",
      comment);
  if (result.checkable) {
    verdict.add("checkable detail", -10);
  }

  return result;
}
