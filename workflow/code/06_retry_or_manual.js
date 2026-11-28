// Node: "Retry or Manual Routing"  (Code, Run Once for All Items)
// Bounded retry: the initial attempt (0) plus at most two retries (attempts 1 and 2).
const MAX_RETRIES = 2;
const { violations, attempt } = $input.first().json;
const reasons = violations.map((x) => `${x.code}: ${x.message}`);

if (attempt < MAX_RETRIES) {
  return [{
    json: {
      retry: true,
      attempt,
      reasons,
      feedback: 'Your previous answer was rejected. Fix these problems and reply with the corrected JSON object only:\n'
        + reasons.map((r) => `- ${r}`).join('\n'),
    },
  }];
}
return [{ json: { retry: false, manual: true, attempt, reasons } }];
