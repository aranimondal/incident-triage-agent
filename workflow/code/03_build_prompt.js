// Node: "Build Agent Prompt"  (Code, Run Once for All Items) - head of the retry loop.
// $runIndex is 0 on the first pass and increases by one each time the loop comes back here.
const e = $('Derive Severity and Urgency').first().json;
const attempt = $runIndex;

let feedback = '';
if (attempt > 0) {
  try { feedback = $('Retry or Manual Routing').last().json.feedback || ''; } catch (err) { feedback = ''; }
}

const lines = [
  'Route this incident (text is already redacted).',
  `error_summary: ${e.error_summary}`,
  `specific_error: ${e.specific_error || '(none given)'}`,
  `users_affected: ${e.users_affected}`,
  `minutes_since_start: ${e.minutes_since_start}`,
  `severity_hint: ${e.severity_hint} (${e.severity_reason})`,
  `urgency: ${e.urgency}`,
];
if (feedback) lines.push('', feedback);

return [{ json: { prompt: lines.join('\n'), attempt } }];
