// The Pi / oh-my-pi extension under a stand-in host, for adapters/pi/test_extension.py.
//
//   node adapters/pi/contract_harness.mjs <pi|omp> <cases.json>
//
// Loads extension.ts as the host would (default export called with the extension API; oh-my-pi's
// API carries `zod`, Pi's does not), then calls the registered handlers with each case's event
// and context and prints {agent, handlers, results} as JSON. `undefined` comes back as null.
import { readFileSync } from "node:fs";
import ext from "./extension.ts";

const [host, casesPath] = process.argv.slice(2);
const cases = JSON.parse(readFileSync(casesPath, "utf8"));
const handlers = {};
const api = { on(name, fn) { (handlers[name] ||= []).push(fn); } };
if (host === "omp") api.zod = {};
ext(api);
const results = [];
for (const c of cases) {
	const fns = handlers[c.event] || [];
	let r = null;
	try {
		for (const fn of fns) {
			const v = await fn(c.payload, c.ctx || {});
			if (v !== undefined) r = v;
		}
	} catch (e) {
		r = { threw: String(e) };
	}
	results.push(r === undefined ? null : r);
}
process.stdout.write(JSON.stringify({ agent: process.env.IMPRIMATUR_AGENT, handlers: Object.keys(handlers).sort(), results }));
