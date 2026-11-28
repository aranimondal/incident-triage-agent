// Runs one n8n Code-node body outside n8n with a mocked execution context.
// usage: node run_code_node.js <code.js> <context.json>
// context: { input: <json of $input.first()>, runIndex: n, nodes: { "Node Name": [json, ...] } }
const fs = require('fs');

const [, , codeFile, ctxFile] = process.argv;
const ctx = JSON.parse(fs.readFileSync(ctxFile, 'utf8'));
const code = fs.readFileSync(codeFile, 'utf8');

const wrap = (name) => {
  if (!(name in ctx.nodes)) throw new Error(`Node '${name}' hasn't been executed`);
  const items = ctx.nodes[name].map((json) => ({ json }));
  return { first: () => items[0], last: () => items[items.length - 1], all: () => items };
};
const $input = { first: () => ({ json: ctx.input }) };

try {
  const run = new Function('$input', '$', '$runIndex', code);
  process.stdout.write(JSON.stringify(run($input, wrap, ctx.runIndex || 0)));
} catch (err) {
  process.stdout.write(JSON.stringify({ error: err.message }));
}
