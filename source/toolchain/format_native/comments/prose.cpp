// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/comments/prose.hpp"

#include "toolchain/format_native/comments/pattern.hpp"
#include "toolchain/format_native/comments/reasoning.hpp"
#include "toolchain/format_native/comments/text.hpp"
#include "toolchain/format_native/comments/wording.hpp"

#include <set>

using namespace Toolchain::FormatNative;

auto Comments::Prose::classify(std::string_view source) -> Verdict {
  Verdict verdict;
  const auto comment = Text::normalize(source);
  if (Text::license(source)) {
    verdict.score = 0;
    verdict.signals.push_back({"license metadata", -45});
    return verdict;
  }

  std::string grammar;
  for (const auto line : Text::lines(source)) {
    if (!Text::normalize(line).starts_with("auto ")) {
      grammar.append(line);
      grammar += '\n';
    }
  }

  grammar = Text::normalize(grammar);

  auto punctuation = Pattern::replace(R"(`[^`]*`)", comment, "");
  punctuation = Pattern::replace(R"(\]\([^)]*\))", punctuation, "]");
  punctuation = Pattern::replace(R"(https?://\S+)", punctuation, "");

  const auto words = Text::words(comment);
  bool prohibited = false;
  for (const auto word : words) {
    const auto lower = Text::lower(word);
    if (lower.find("admiss") != std::string::npos || lower.find("admit") != std::string::npos) {
      prohibited = true;
    }
  }

  const bool imperative =
      !words.empty() &&
      Pattern::full(
          R"(add|build|check|create|generate|get|handle|initialize|keep|make|return|set|update|use)",
          words[0]);
  const bool heading = words.size() >= 1 && words.size() <= 7 && !imperative &&
                       Pattern::full(R"([A-Za-z]+(?:\s+[A-Za-z]+){0,6})", comment) &&
                       !Pattern::full(R"(fixme|todo)", words[0]);
  std::size_t bullets = 0;
  for (const auto line : Text::lines(source)) {
    bullets += Pattern::has(R"(^\s*(?:(?://|#)\s+)?\*\s+)", line);
  }

  const bool namespace_annotation =
      Pattern::full(R"((?:end\s+)?namespace(?:\s+[A-Za-z_][A-Za-z0-9_:]*)?)", comment);
  if (prohibited) {
    verdict.add(
        "replace 'admit' wording with what the code accepts and under which conditions", 100, 100);
  }

  if (Pattern::has(
          R"(\b(?:owned\s+(?:allocations?|data|lifetimes?|memory|objects?|resources?|)"
          R"(state|storage|threads?|values?)|owning\s+(?:factory|lifetime|member|policy|)"
          R"(thread)|ownership\s+(?:can\b|state\b)|owns\s+(?:(?:a|an|one|)"
          R"(its)\s+)?(?:native\s+)?(?:execution\s+)?(?:context|identity|lifetime)|)"
          R"((?:policy|result)\s+owns\s+(?:its\s+)?(?:storage|transition)|(?:one|)"
          R"(two)\s+owners?\b))",
          comment)) {
    verdict.add("ambiguous ownership claim", 70, 70);
  }

  if (namespace_annotation) {
    verdict.add("namespace annotation", -45);
  }

  if (Pattern::full(
          R"((?:'[^']*'|"[^"]*"|[A-Z]+\d+\.?|0x[0-9A-Fa-f]+|\d+|[+*/%=<>!&|^~?-]))", comment,
          false)) {
    verdict.add("literal annotation", -45);
  }

  if (heading) {
    verdict.add("structural heading", -10);
  }

  if (words.size() >= 5 && words.size() <= 10 && !heading) {
    verdict.add("thin explanation", 10);
  }

  const auto hyphens = Pattern::replace(
      R"(\b(?:SHA-(?:1|224|256|384|512)|UTF-(?:8|16|32)|x86-64)\b)", punctuation, "");
  const bool joined = Pattern::has(R"([A-Za-z0-9]-[A-Za-z0-9])", hyphens);
  if (joined || hyphens.find("–") != std::string::npos || hyphens.find("—") != std::string::npos) {
    verdict.add("hyphenated prose", 32);
  }

  if (punctuation.find(';') != std::string::npos) {
    verdict.add("semicolon joined prose", 100, 100);
  }

  Wording::collect(comment, verdict);

  const bool canned = Pattern::has(
      R"(\b(?:note that|it is important|in conclusion|as mentioned|for completeness|)"
      R"(needless to say)\b)",
      comment);
  const bool vague = Pattern::has(R"(\b(?:some form|another form|in some way)\b)", comment);
  if (canned) {
    verdict.add("canned framing", 18);
  }

  if (vague) {
    verdict.add("vague semantic scope", 18);
  }

  if (canned && vague) {
    verdict.add("stacked abstraction", 10);
  }

  const bool contradictory = Pattern::has(
      R"(\b(?:Satisfied|Success)\s+(?:provides|returns|supplies)\s+(?:neither|no|nothing)\b)",
      comment);
  const bool status_actor = Pattern::has(
      R"(\b(?:Satisfied|Success)\s+(?:allocates?|calls?|constructs?|copies|creates?|)"
      R"(establishes?|fills?|generates?|invokes?|provides|publishes?|returns?|stores|)"
      R"(supplies|transfers|writes?)\b)",
      comment);
  if (contradictory) {
    verdict.add("contradictory status action", 80, 70);
  }

  if (status_actor && !contradictory) {
    verdict.add("status used as operational actor", 20, 60);
  }

  const bool extends = Pattern::has(
      R"(\bcopying\b[^.!?]{0,140}\b(?:acquires?|extends?|)"
      R"(grants?)\b[^.!?]{0,50}\b(?:access|lifetime|ownership)\b)",
      comment);
  const bool denies = Pattern::has(
      R"(\bcopying\b[^.!?]{0,140}\b(?:cannot|does not|)"
      R"(never)\b[^.!?]{0,50}\b(?:acquires?|extends?|grants?)\b)",
      comment);
  if (extends && !denies) {
    verdict.add("copy claims lifetime transfer", 20, 65);
  }

  const bool benefit = Pattern::has(
      R"(\b(?:ensure(?:s|d|ing)?|provide(?:s|d|ing)?|allow(?:s|ed|ing)?|handle(?:s|d|)"
      R"(ing)?|responsible for|improve(?:s|d|ing)?|optimi[sz](?:e|es|ed|ing)|)"
      R"(efficient(?:ly)?|can)\b)",
      comment);
  const auto evidence = Reasoning::collect(comment, benefit, verdict);
  const auto abstract =
      Pattern::all(
          R"(\b(?:behavior|canonical|concerns?|configuration|description|details?|form|)"
          R"(geometry|invariants?|logic|normalization|requirements?|state|structure)\b)",
          comment)
          .size();
  if (words.size() >= 50 && abstract >= 5 && evidence.guarantees == 0 && bullets == 0) {
    verdict.add("abstract inventory", 28);
  }

  if (bullets >= 2) {
    verdict.add("explicit inventory", -10);
  }

  const auto ownership =
      Pattern::all(
          R"(\b(?:acquir(?:e|es|ed|ing)|answers?|bind(?:s|ing)?|borrow(?:s|ed|ing)?|)"
          R"(caller|keeps?|produces?|release(?:s|d|ing)?|retain(?:s|ed|ing)?|state|)"
          R"(storage)\b)",
          comment)
          .size();
  const bool domain = Pattern::has(
      R"(\b(?:ABI|anchor|callback|compile(?:s|d|ing)?|compiler|context|CUDA|emission|)"
      R"(entry|execution|filesystem|function|host|launch|module|native (?:code|path)|)"
      R"(path|serialization|source)\b)",
      comment);
  if (words.size() >= 30 && ownership >= 5 && !domain) {
    verdict.add("ownership-only inventory", 45);
  }

  std::set<std::string> mechanisms;
  for (const auto& match : Pattern::all(
           R"(\b(?:API|ABI|binding|buffer|bytes|callback|context|contract|descriptor|)"
           R"(frame|image|interface|label|layout|module|name|policy|pool|result|role|)"
           R"(sampler|set|shader|state|storage|view)\b)",
           comment)) {
    mechanisms.insert(Text::lower(match.groups[0]));
  }

  const auto sentences = Pattern::all(R"([.!?](?:\s|$))", comment).size();
  if (words.size() <= 40 && sentences <= 2 && mechanisms.size() >= 5 && !evidence.causal &&
      evidence.guarantees == 0 && !evidence.lifetime && !evidence.tradeoff && !evidence.empirical) {
    verdict.add("compressed mechanism", 30);
  }

  const bool substantive = evidence.causal || evidence.guarantees != 0 || evidence.lifetime ||
                           evidence.tradeoff || evidence.empirical || evidence.identifiers ||
                           evidence.technical >= 2 || evidence.checkable || bullets >= 2 ||
                           evidence.stated_benefit || evidence.test_purpose;
  if (words.size() >= 10 && !heading && !substantive) {
    verdict.add("unsupported description", 15);
  }

  const bool opener = Pattern::has(R"(^(?:this|these|those|it)\b)", comment);
  const bool reference = Pattern::has(R"(\b(?:this|these|those|it)\b)", comment);
  if ((words.size() <= 25 && opener) || (words.size() <= 15 && reference && !evidence.causal)) {
    verdict.add("unresolved reference", 8);
  }

  if (imperative && !evidence.causal) {
    verdict.add("imperative narration", 35);
  }

  const bool lowercase = !grammar.empty() && grammar[0] >= 'a' && grammar[0] <= 'z';
  if (lowercase && !namespace_annotation && !heading) {
    verdict.add("unmarked identifier", 25, 40);
  }

  if (Pattern::has(R"([.!?]\s+[a-z][A-Za-z0-9_]*\b)", grammar, false)) {
    verdict.add("unmarked sentence identifier", 25, 40);
  }

  verdict.finish();
  return verdict;
}
