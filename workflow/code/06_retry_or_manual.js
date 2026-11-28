// Node: "Retry or Manual Routing"  (Code, Run Once for All Items)
// Bounded retry: the initial attempt (0) plus at most two retries (attempts 1 and 2).
// rejection_log accumulates every rejection so the retry count and reasons are visible in the
// execution data of this node and of Final Output.
const MAX_RETRIES = 2;
const { violations, attempt } = $input.first().json;
const reasons = violations.map((x) => `${x.code}: ${x.message}`);
const earlier = $('Build Agent Prompt').last().json.rejection_log || [];
const rejectionLog = [...earlier, `attempt ${attempt + 1} rejected: ${reasons.join(' | ')}`];

if (attempt < MAX_RETRIES) {
  return [{
    json: {
      retry: true,
      attempt,
      reasons,
      rejection_log: rejectionLog,
      feedback: 'Your previous answer was rejected. Fix these problems and reply with the corrected JSON object only:\n'
        + reasons.map((r) => `- ${r}`).join('\n'),
    },
  }];
}
return [{ json: { retry: false, manual: true, attempt, reasons, rejection_log: rejectionLog } }];
