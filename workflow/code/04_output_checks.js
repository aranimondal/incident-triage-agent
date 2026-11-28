// Node: "Output Checks"  (Code, Run Once for All Items) - deterministic guardrail.
// Mirrors src/incident_triage/guardrails.py. Never edits the decision; it only reports.
const raw = $input.first().json.output;
const e = $('Derive Severity and Urgency').first().json;
const teams = $('Read Team Directory').all().map((i) => i.json);
const history = $('Read Incident History').all().map((i) => i.json);
const attempt = $runIndex;

const SEV = { low: 0, medium: 1, high: 2 };
const ESCALATION = /\b(escalat\w*|page[ds]?|paging|call|phone|notify|alert|contact|raise)\b/i;
const MONITOR_ONLY = /\b(just|only|simply)\s+(monitor|watch|wait)\b|\bmonitor(ing)?\b|\bkeep(ing)?\s+an\s+eye\b|\bwait\s+and\s+see\b|\bno\s+(further\s+)?action\b|\bdo\s+nothing\b|\bnothing\s+(to\s+do|needed)\b/i;
const REQUIRED = ['incident_summary', 'severity', 'severity_justification', 'primary_team',
  'first_action', 'matched_incident_id', 'customer_message'];

const violations = [];
let decision = null;

try {
  const match = String(raw ?? '').match(/\{[\s\S]*\}/);
  if (!match) throw new Error('no JSON object in the reply');
  decision = JSON.parse(match[0]);
  const missing = REQUIRED.filter((k) => decision[k] === undefined || decision[k] === null || decision[k] === '');
  if (missing.length) throw new Error('missing fields: ' + missing.join(', '));
  if (!Object.prototype.hasOwnProperty.call(SEV, decision.severity)) {
    throw new Error('severity must be low, medium or high');
  }
} catch (err) {
  violations.push({ code: 'MALFORMED_OUTPUT', message: `Reply was not a valid decision object: ${err.message}` });
  decision = null;
}

if (decision) {
  const names = teams.map((t) => t.team);
  if (!names.includes(decision.primary_team)) {
    violations.push({
      code: 'UNKNOWN_TEAM',
      message: `'${decision.primary_team}' is not a team in the Team Directory. Use exactly one of: ${names.join(', ')}.`,
    });
  }
  if (decision.matched_incident_id !== 'None' && !history.some((h) => h.incident_id === decision.matched_incident_id)) {
    violations.push({
      code: 'UNKNOWN_INCIDENT_ID',
      message: `'${decision.matched_incident_id}' does not exist in Incident History. Use "None" or an id returned by the Incident History tool.`,
    });
  }
  if (SEV[decision.severity] < SEV[e.severity_hint]) {
    violations.push({
      code: 'SEVERITY_DOWNGRADED',
      message: `Severity '${decision.severity}' is below the reported severity '${e.severity_hint}'. Do not downgrade.`,
    });
  }
  if (e.severity_hint === 'high' && MONITOR_ONLY.test(decision.first_action) && !ESCALATION.test(decision.first_action)) {
    violations.push({
      code: 'MONITOR_ONLY_HIGH',
      message: 'A high-severity incident cannot get a monitor-only first action. Escalate to the team immediately.',
    });
  }
}

return [{ json: { passed: violations.length === 0, violations, decision, attempt } }];
