// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

#include "toolchain/format_native/comments/wording.hpp"

#include "toolchain/format_native/comments/pattern.hpp"

using namespace Toolchain::FormatNative;

struct WordingRule {
  const char* expression;
  const char* name;
  int points;
  int floor;
};

static const WordingRule rules[] = {
  {R"rule(\b(?:simple|simply|obvious(?:ly)?|easy|straightforward|seamless(?:ly)?|)rule"
   R"rule(robust|flexible|clean(?:ly)?|elegant|comprehensive|powerful|conventional)\b)rule",
   "generic praise", 43, 0},
  {R"rule(\b(?:answers?|questions?)\b)rule", "placeholder protocol term", 20, 60},
  {R"rule(\badditional overhead\b)rule", "unsupported overhead", 15, 0},
  {R"rule(\bthis (?:function|method|class|code|logic|implementation|loop)\b|)rule"
   R"rule(\b(?:helper|utility) (?:function|method|class)\b)rule",
   "generic subject", 16, 0},
  {R"rule(\b(?:generator for (?:creating|generating)|helper (?:that|to) help|)rule"
   R"rule(function (?:that|to) function)\b)rule",
   "tautology", 26, 0},
  {R"rule(\b(?:Satisfied|Success)\b[^.!?]{0,100}\b(?:invalid|unavailable|unusable|)rule"
   R"rule(nothing|neither|no usable)\b|\b(?:Unknown|Rejected|)rule"
   R"rule(Failure)\b[^.!?]{0,100}\b(?:publishes?|supplies|returns|)rule"
   R"rule(produces)\b[^.!?]{0,60}\b(?:complete|usable|valid)\s+(?:API|interface|)rule"
   R"rule(record)\b|\b(?:Unknown|Rejected|)rule"
   R"rule(Failure)\b[^.!?]{0,100}\bcontains\b\s+(?:the\s+|an?\s+)?(?:complete|usable|)rule"
   R"rule(valid)\s+(?:API|interface|record)\b)rule",
   "contradictory binding outcome", 80, 75},
  {R"rule(\bif\b[^,.!?;]{1,60}\bif\b)rule", "malformed conditional", 15, 65},
  {R"rule(\b(?:caller|callee|consumer|provider)\s+(?:now\s+)?owns?\s+(?:(?:a|an|)rule"
   R"rule(the)\s+)?(?:new\s+)?lifetime\b)rule",
   "lifetime treated as a resource", 15, 65},
  {R"rule(\bdata\b[^.!?]{0,100}\bincluding\s+(?:callables?|functions?)\b)rule",
   "pointer category confusion", 10, 60},
  {R"rule(\b(?:supports|support (?:answer|result))\b[^.!?]{0,120}\b(?:gains?|grants?|)rule"
   R"rule(has|obtains?|provides|supplies)\s+(?:direct\s+)?callable access\b)rule",
   "semantic probe used as binding", 20, 65},
  {R"rule(\b(?:is|are|was|were) borrowed\b)rule", "contract shorthand", 25, 0},
  {R"rule(\b(?:frame|buffer|bytes|data|storage|view)\s+is borrowed until\b)rule",
   "borrowed data shorthand", 20, 0},
  {R"rule(\bborrowed lifetimes?\b)rule", "borrowed lifetime shorthand", 20, 0},
  {R"rule(\b(?:has|have|is|are|was|were) (?:already )?(?:established|handled|managed|)rule"
   R"rule(ensured|provided)\b)rule",
   "unsupported assurance", 10, 0},
  {R"rule(^(?:contains?|holds?|stores?) all (?:of )?the\b)rule", "type narration", 24, 60},
  {R"rule(\b(?:mini|just about|mostly fine|somehow|stuff|various things)\b)rule",
   "imprecise qualification", 12, 0},
  {R"rule(^(?:lane|row|column|branch|case|pass|phase)\s+\d+\s*\(\s*same as (?:lane|)rule"
   R"rule(row|column|branch|case|pass|phase)\s+\d+\s*\)$)rule",
   "duplicate label", 25, 0},
};

auto Comments::Wording::collect(std::string_view comment, Verdict& verdict) -> void {
  for (const auto& rule : rules) {
    if (Pattern::has(rule.expression, comment)) {
      verdict.add(rule.name, rule.points, rule.floor);
    }
  }
}
