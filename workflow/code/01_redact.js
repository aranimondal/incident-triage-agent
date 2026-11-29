// Node: "Redact Sensitive Text"  (Code, Run Once for All Items)
// Validates the form input, then masks emails, tokens, phone numbers and long numbers
// BEFORE anything reaches the agent. Mirrors src/incident_triage/intake.py.
const src = $input.first().json;
const problems = [];

const summary = String(src.error_summary ?? '').trim();
if (summary.length < 10) problems.push('error_summary must be at least 10 characters');
if (summary.length > 2000) problems.push('error_summary must be at most 2000 characters');

const toCount = (value, name) => {
  const n = Number(value === '' || value === undefined || value === null ? 0 : value);
  if (!Number.isInteger(n) || n < 0) {
    problems.push(`${name} must be a whole number >= 0`);
    return 0;
  }
  return n;
};
const usersAffected = toCount(src.users_affected, 'users_affected');
const minutesSinceStart = toCount(src.minutes_since_start, 'minutes_since_start');
if (problems.length) throw new Error('Invalid incident input: ' + problems.join('; '));

const PATTERNS = [
  [/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g, '[EMAIL]'],
  [/\b(?:sk-|AKIA|ghp_|xox[a-z]-)[A-Za-z0-9_-]{8,}\b|\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{20,}\b/g, '[TOKEN]'],
  [/\+\d[\d ()-]{7,}\d|\(\d{3}\)[ -]?\d{3}[ -]?\d{4}/g, '[PHONE]'],
  [/\b\d{9,}\b|\b\d{4}(?:[ -]\d{4}){2,3}\b|\b\d{4}[ -]\d{6}[ -]\d{5}\b|\b\d{3}[ -]\d{3}[ -]\d{4}\b/g, '[NUMBER]'],
];

let redactions = 0;
const redact = (text) => {
  let out = String(text ?? '');
  for (const [pattern, label] of PATTERNS) {
    out = out.replace(pattern, () => { redactions += 1; return label; });
  }
  return out;
};

return [{
  json: {
    error_summary: redact(summary),
    specific_error: redact(String(src.specific_error ?? '').trim().slice(0, 2000)),
    users_affected: usersAffected,
    minutes_since_start: minutesSinceStart,
    redactions,
  },
}];
