// Offline validation of the n8n export against the real node definitions shipped in the
// `n8n-nodes-base` package. This is NOT a substitute for importing into n8n; it catches unknown
// node types/versions, misspelled parameters and missing required parameters.
//
//   npm install n8n-workflow@2.49.6 && npm pack n8n-nodes-base@2.49.8 && tar xzf n8n-nodes-base-*.tgz
//   N8N_NODES_BASE=$PWD/package node scripts/validate_n8n_export.js
//
// AI nodes from @n8n/n8n-nodes-langchain are checked by name/version only (see AI_NODES).
const fs = require('fs');
const path = require('path');

const root = process.env.N8N_NODES_BASE;
if (!root) { console.error('Set N8N_NODES_BASE to the extracted n8n-nodes-base package dir'); process.exit(2); }
const { NodeHelpers } = require('n8n-workflow');

const FILES = {
  if: 'If/If.node.js', set: 'Set/Set.node.js', code: 'Code/Code.node.js',
  manualTrigger: 'ManualTrigger/ManualTrigger.node.js', googleSheets: 'Google/Sheet/GoogleSheets.node.js',
  stickyNote: 'StickyNote/StickyNote.node.js',
};
// Not loadable without the full langchain dependency tree; versions confirmed from the package.
const AI_NODES = { '@n8n/n8n-nodes-langchain.agent': [1.7], '@n8n/n8n-nodes-langchain.lmChatOpenAi': [1.2] };
const TOOL_ONLY_PARAMS = ['descriptionType', 'toolDescription'];

const exportPath = process.argv[2] || path.join(__dirname, '..', 'workflow', 'shopnow-incident-routing.n8n.json');
const wf = JSON.parse(fs.readFileSync(exportPath, 'utf8'));
const problems = [];
const report = [];

for (const node of wf.nodes) {
  const tag = `${node.name} (${node.type} v${node.typeVersion})`;
  if (AI_NODES[node.type]) {
    if (!AI_NODES[node.type].includes(node.typeVersion)) problems.push(`${tag}: version not in ${AI_NODES[node.type]}`);
    report.push(`checked by name/version only: ${tag}`);
    continue;
  }
  let short = node.type.replace('n8n-nodes-base.', '');
  const isTool = short.endsWith('Tool');
  if (isTool) short = short.slice(0, -4);
  if (!FILES[short]) { problems.push(`${tag}: unknown node type`); continue; }

  const mod = require(path.join(root, 'dist', 'nodes', FILES[short]));
  const instance = new mod[Object.keys(mod).find((k) => typeof mod[k] === 'function')]();
  const desc = instance.nodeVersions ? (instance.nodeVersions[node.typeVersion] || {}).description : instance.description;
  if (!desc) { problems.push(`${tag}: version not available`); continue; }

  const full = NodeHelpers.getNodeParameters(desc.properties, node.parameters, true, false, node);
  const known = new Set(Object.keys(full || {}));
  for (const key of Object.keys(node.parameters)) {
    if (!known.has(key) && !(isTool && TOOL_ONLY_PARAMS.includes(key))) problems.push(`${tag}: unknown parameter '${key}'`);
  }
  const issues = NodeHelpers.getNodeParametersIssues(desc.properties, node);
  const paramIssues = issues && issues.parameters ? issues.parameters : {};
  for (const [p, msgs] of Object.entries(paramIssues)) problems.push(`${tag}: parameter '${p}': ${msgs.join('; ')}`);
  report.push(`ok: ${tag}`);
}

const names = new Set(wf.nodes.map((n) => n.name));
for (const [src, outs] of Object.entries(wf.connections)) {
  if (!names.has(src)) problems.push(`connection from unknown node ${src}`);
  for (const branches of Object.values(outs)) for (const b of branches) for (const l of b) {
    if (!names.has(l.node)) problems.push(`connection ${src} -> unknown node ${l.node}`);
  }
}
console.log(report.join('\n'));
if (problems.length) { console.error('\nPROBLEMS:\n- ' + problems.join('\n- ')); process.exit(1); }
console.log(`\n${wf.nodes.length} nodes validated, no problems`);
