// Node: "Final Output"  (Code, Run Once for All Items)
// Front-desk summary. Plain text, no JSON. Contact details are looked up in the Team Directory
// sheet by exact team name; nothing the model wrote is used for contacts.
const input = $input.first().json;
const e = $('Derive Severity and Urgency').first().json;
const teams = $('Read Team Directory').all().map((i) => i.json);
const history = $('Read Incident History').all().map((i) => i.json);
const attempts = input.attempt + 1;
// Rejections from earlier attempts (empty when the first answer passed).
let rejectionLog = input.rejection_log || [];
if (!input.manual) {
  try { rejectionLog = $('Build Agent Prompt').last().json.rejection_log || []; } catch (err) { rejectionLog = []; }
}
const retriesUsed = attempts - 1;

if (input.manual) {
  const fallback = teams.find((t) => String(t.catch_all).toUpperCase() === 'TRUE');
  const lines = [
    'MANUAL ROUTING REQUIRED',
    `The system could not produce a validated recommendation after ${attempts} attempts.`,
    'Please route this incident by hand.',
    `SEVERITY REPORTED: ${e.severity_hint.toUpperCase()}`,
  ];
  if (e.severity_hint === 'high') lines.push('This is high severity: do not wait. Ask a team lead to route it now.');
  if (fallback) lines.push(`If unsure, hand it to ${fallback.team}: ${fallback.on_call_contact} (${fallback.escalation_channel}).`);
  lines.push('Reasons the checks failed: ' + input.reasons.join('; '));
  return [{ json: { status: 'manual_routing', attempts, retries_used: retriesUsed, rejection_log: rejectionLog, summary: lines.join('\n') } }];
}

const d = input.decision;
const team = teams.find((t) => t.team === d.primary_team); // exact match, validated upstream
const past = d.matched_incident_id === 'None' ? null : history.find((h) => h.incident_id === d.matched_incident_id);
const lines = [
  `INCIDENT: ${d.incident_summary}`,
  `SEVERITY: ${d.severity.toUpperCase()} (${d.severity_justification})`,
  '',
  `SEND TO:  ${team.team}`,
  `CONTACT:  ${team.on_call_contact}   CHANNEL: ${team.escalation_channel}`,
  '',
  `DO THIS FIRST: ${d.first_action}`,
  '',
];
if (past) {
  lines.push(`SEEN BEFORE: ${past.incident_id}, resolved by ${past.resolving_team}.`);
  lines.push(`  Cause: ${past.root_cause}. Fix: ${past.resolution}.`);
} else {
  lines.push('SEEN BEFORE: No similar past incident found.');
}
lines.push('', `TELL THE CUSTOMER: "${d.customer_message}"`, `CONFIDENCE: ${d.confidence || 'medium'}`);

return [{ json: { status: 'routed', attempts, retries_used: retriesUsed, rejection_log: rejectionLog, summary: lines.join('\n') } }];
