// Node: "Derive Severity and Urgency"  (Code, Run Once for All Items)
// Thresholds (rationale in docs/design-decisions.md; mirrors src/incident_triage/intake.py):
//   severity: users >= 100 -> high, >= 10 -> medium, else low
//             +1 level if the report involves money / checkout / an outage
//             +1 level if unresolved for >= 60 minutes; capped at high
//   urgency:  < 15 min new, < 120 min ongoing, otherwise prolonged
const d = $input.first().json;
const LEVELS = ['low', 'medium', 'high'];
const text = `${d.error_summary} ${d.specific_error}`;

let level = d.users_affected >= 100 ? 2 : d.users_affected >= 10 ? 1 : 0;
const reasons = [`${d.users_affected} customers affected`];
if (/\b(charged|charge|payment|checkout|refund|outage|down|data loss|breach|security)\b/i.test(text) && level < 2) {
  level += 1;
  reasons.push('involves payments/checkout or an outage');
}
if (d.minutes_since_start >= 60 && level < 2) {
  level += 1;
  reasons.push(`unresolved for ${d.minutes_since_start} minutes`);
}
const urgency = d.minutes_since_start < 15 ? 'new' : d.minutes_since_start < 120 ? 'ongoing' : 'prolonged';

return [{
  json: { ...d, severity_hint: LEVELS[level], severity_reason: reasons.join('; '), urgency },
}];
