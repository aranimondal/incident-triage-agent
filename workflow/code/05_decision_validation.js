// Node: "Decision Validation"  (Code, Run Once for All Items) - rule-based, no extra LLM call.
// Mirrors src/incident_triage/decision_validator.py. Reports problems; never rewrites the decision.
const { decision, attempt } = $input.first().json;
const e = $('Derive Severity and Urgency').first().json;
const teams = $('Read Team Directory').all().map((i) => i.json);
const history = $('Read Incident History').all().map((i) => i.json);

const SEV = { low: 0, medium: 1, high: 2 };
const ESCALATION = /\b(escalat\w*|page[ds]?|paging|call|phone|notify|alert|contact|raise)\b/i;
const MONITOR_ONLY = /\b(just|only|simply)\s+(monitor|watch|wait)\b|\bmonitor(ing)?\b|\bkeep(ing)?\s+an\s+eye\b|\bwait\s+and\s+see\b|\bno\s+(further\s+)?action\b|\bdo\s+nothing\b|\bnothing\s+(to\s+do|needed)\b/i;
const URGENT = /\b(now|immediately|urgent\w*|right away|straight away|asap)\b/i;
const ACTION_VERB = /\b(escalat\w*|page|call|phone|contact|email|notify|raise|post|log|open|create|send|ask|check|verify|route|pass|inform|tell|file|hand)\b/i;
const APOLOGY = /\b(sorry|apolog\w*)\b/i;
const PRIORITY = /\b(priority|urgent\w*|escalated|investigating|right now)\b/i;
const DISMISSIVE = /no worries|nothing to worry|not a big deal|no rush|whenever|\bminor\b|small issue/i;
const ALARMIST = /\b(critical|emergency|major outage|severe|disaster|panic)\b/i;
const INTERNAL_REF = /\bINC-\d+\b|@\S+\.\w+|#[a-z][\w-]+/i;

// Severity the action and tone must be proportionate to: the higher of hint and agent's own.
const severity = SEV[decision.severity] >= SEV[e.severity_hint] ? decision.severity : e.severity_hint;
const action = decision.first_action;
const msg = decision.customer_message;
const monitorOnly = MONITOR_ONLY.test(action) && !ESCALATION.test(action);
const v = [];

if (action.split(/\s+/).length < 6 || !ACTION_VERB.test(action)) {
  v.push({ code: 'ACTION_VAGUE', message: 'First action must be a concrete step.' });
}
if (severity === 'medium' || severity === 'high') {
  const team = teams.find((t) => t.team === decision.primary_team);
  const needles = [decision.primary_team, team && team.on_call_contact, team && team.escalation_channel].filter(Boolean);
  if (!needles.some((n) => action.toLowerCase().includes(String(n).toLowerCase()))) {
    v.push({ code: 'ACTION_NOT_ROUTED', message: 'First action must name the team, its contact or its channel.' });
  }
  if (monitorOnly) {
    v.push({ code: 'ACTION_DISPROPORTIONATE', message: `A monitor-only action is not proportionate to ${severity} severity.` });
  }
}
if (severity === 'high' && !(ESCALATION.test(action) && URGENT.test(action))) {
  v.push({ code: 'ACTION_NOT_URGENT', message: "High severity needs an urgent escalation (e.g. 'Escalate now: page ...')." });
}
if (severity === 'low' && ESCALATION.test(action) && URGENT.test(action)) {
  v.push({ code: 'ACTION_CONTRADICTS_SEVERITY', message: 'Low severity should not trigger an urgent escalation.' });
}
if (severity === 'high') {
  if (!(APOLOGY.test(msg) && PRIORITY.test(msg)) || DISMISSIVE.test(msg)) {
    v.push({ code: 'TONE_TOO_LIGHT', message: 'High severity message must apologise, state it is a priority, and avoid dismissive wording.' });
  }
} else if (ALARMIST.test(msg)) {
  v.push({ code: 'TONE_TOO_ALARMING', message: `Alarmist wording is out of proportion for ${severity} severity.` });
}
if (INTERNAL_REF.test(msg)) {
  v.push({ code: 'INTERNAL_DETAIL_IN_CUSTOMER_MESSAGE', message: 'Customer message must not contain incident ids, emails or channels.' });
}
if (decision.matched_incident_id !== 'None' && !String(decision.historical_learning ?? '').trim()
    && history.some((h) => h.incident_id === decision.matched_incident_id)) {
  v.push({ code: 'MISSING_HISTORICAL_LEARNING', message: 'State what the matched incident teaches (root cause and fix).' });
}

return [{ json: { passed: v.length === 0, violations: v, decision, attempt } }];
