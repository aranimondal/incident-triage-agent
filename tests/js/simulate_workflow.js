// Minimal executor for the exported workflow graph. It is NOT n8n: it interprets only the node
// types used in the export (manualTrigger, set, code, googleSheets, if, agent) so that the wiring,
// the retry loop, $runIndex handling and `$('Node')` lookups can be exercised offline.
// The Google Sheets nodes return caller-supplied rows; the AI Agent returns scripted replies.
//
// usage: node simulate_workflow.js <scenario.json>
//   scenario: { workflow, sheets: {"Team Directory": [...], "Incident History": [...]},
//               input: {...form fields...}, agent: [ "reply text" | {"error": "msg"} , ... ] }
const fs = require('fs');

const sc = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const wf = JSON.parse(fs.readFileSync(sc.workflow, 'utf8'));
const nodes = Object.fromEntries(wf.nodes.map((n) => [n.name, n]));
const runs = {}; // name -> array of runs, each an array of items
const trace = [];
const prompts = [];
let agentCalls = 0;

const accessor = (name) => {
  if (!runs[name]) throw new Error(`Node '${name}' hasn't been executed`);
  const items = runs[name][runs[name].length - 1];
  return { first: () => items[0], last: () => items[items.length - 1], all: () => items };
};

const evalIf = (node, item) => {
  const cond = node.parameters.conditions.conditions[0];
  const m = /^=\{\{\s*\$json\.(\w+)\s*\}\}$/.exec(cond.leftValue);
  if (!m || cond.operator.type !== 'boolean' || cond.operator.operation !== 'true') {
    throw new Error(`unsupported IF condition in ${node.name}`);
  }
  return item.json[m[1]] === true;
};

const execute = (node, items) => {
  const runIndex = (runs[node.name] || []).length;
  switch (node.type) {
    case 'n8n-nodes-base.manualTrigger': return [{ json: {} }];
    case 'n8n-nodes-base.set': {
      const out = {};
      for (const a of node.parameters.assignments.assignments) out[a.name] = sc.input[a.name] ?? a.value;
      return [{ json: out }];
    }
    case 'n8n-nodes-base.googleSheets': {
      const tab = node.parameters.sheetName.value;
      if (!sc.sheets[tab]) throw new Error(`sheet tab '${tab}' not found`);
      return sc.sheets[tab].map((json) => ({ json }));
    }
    case 'n8n-nodes-base.code': {
      const run = new Function('$input', '$', '$runIndex', node.parameters.jsCode);
      return run({ first: () => items[0], all: () => items }, accessor, runIndex);
    }
    case '@n8n/n8n-nodes-langchain.agent': {
      prompts.push(items[0].json.prompt);
      const reply = sc.agent[Math.min(agentCalls, sc.agent.length - 1)];
      agentCalls += 1;
      if (reply && typeof reply === 'object' && reply.error) {
        if (node.onError !== 'continueRegularOutput') throw new Error(reply.error);
        return [{ json: { error: reply.error } }];
      }
      return [{ json: { output: typeof reply === 'string' ? reply : JSON.stringify(reply) } }];
    }
    default: throw new Error(`unsupported node type ${node.type}`);
  }
};

const queue = [{ name: 'Manual Trigger', items: [{ json: {} }] }];
let steps = 0;
let failure = null;
try {
  while (queue.length) {
    if (++steps > 200) throw new Error('step limit exceeded (runaway loop)');
    const { name, items } = queue.shift();
    const node = nodes[name];
    // executeOnce: only the first input item is used
    const input = node.executeOnce ? items.slice(0, 1) : items;
    const out = node.type === 'n8n-nodes-base.if'
      ? input.map((it) => ({ it, ok: evalIf(node, it) }))
      : execute(node, input);
    (runs[name] = runs[name] || []).push(node.type === 'n8n-nodes-base.if' ? input : out);
    trace.push(name);
    const outs = (wf.connections[name] || {}).main || [];
    if (node.type === 'n8n-nodes-base.if') {
      const branch = out[0].ok ? 0 : 1;
      for (const l of outs[branch] || []) queue.push({ name: l.node, items: input });
    } else {
      for (const l of (outs[0] || [])) queue.push({ name: l.node, items: out });
    }
  }
} catch (err) {
  failure = err.message;
}
const final = runs['Final Output'] ? runs['Final Output'].slice(-1)[0][0].json : null;
process.stdout.write(JSON.stringify({ final, trace, prompts, agentCalls, failure }));
