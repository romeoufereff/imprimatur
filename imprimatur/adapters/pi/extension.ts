/**
 * imprimatur's early checks in Pi and in oh-my-pi: one extension, loaded by both through the
 * plugin's package.json (`pi.extensions`; oh-my-pi reads `omp ?? pi`).
 *
 * Every tool call is described in neutral terms and handed to hooks/dispatch.py, which runs the
 * pipeline.json bindings that apply (the same checks the Claude Code hooks run) and answers
 * {block, reason, context}:
 *   tool_call   bash → before-shell, read → before-read, write → before-write;
 *               a refusal returns { block: true, reason }
 *   tool_result write/edit → after-file-change, bash → after-shell; the context (a static
 *               verdict, an export summary) is appended to the tool result the model reads
 *
 * Contracts, from the hosts' docs (checked 2026-12-08):
 *   Pi 1.8.0 docs/extensions.md — `pi.on("tool_call")` may return `{ block, reason }`;
 *     `pi.on("tool_result")` may return `{ content }`; event.toolName, event.input,
 *     event.content, event.isError; bash input { command }, read input { path, offset, limit }.
 *   oh-my-pi 19.4.8 docs/extension-authoring — the same events and returns; a `tool_call`
 *     handler that throws or takes over 30 s blocks the tool, so this one never throws and
 *     gives up after 25 s; `ctx.agent.kind` is "main" or "sub" (and `ctx.agent.name` the agent).
 *
 * It also sets IMPRIMATUR_AGENT ("pi" or "omp") in the process environment, so the shell
 * commands the agent runs (`imprimatur next`) know which adapter's words to print.
 * Fails open: if Python or the engine is missing, every tool runs unchecked.
 */
import { spawn } from "node:child_process";
import * as path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PLUGIN = path.resolve(HERE, "..", "..");
const DISPATCH = path.join(PLUGIN, "hooks", "dispatch.py");
const TIMEOUT_MS = 25000;

type Result = { block?: boolean; reason?: string; context?: string };

function dispatch(adapter: string, event: Record<string, unknown>): Promise<Result | null> {
	return new Promise(resolve => {
		let out = "";
		let done = false;
		const finish = (r: Result | null) => {
			if (!done) {
				done = true;
				resolve(r);
			}
		};
		try {
			const child = spawn(process.env.IMPRIMATUR_PYTHON || "python3", [DISPATCH, "--adapter", adapter], {
				stdio: ["pipe", "pipe", "ignore"],
			});
			const timer = setTimeout(() => {
				child.kill();
				finish(null);
			}, TIMEOUT_MS);
			child.stdout.on("data", (d: unknown) => {
				out += String(d);
			});
			child.on("error", () => {
				clearTimeout(timer);
				finish(null);
			});
			child.on("close", () => {
				clearTimeout(timer);
				try {
					finish(JSON.parse(out));
				} catch {
					finish(null);
				}
			});
			child.stdin.on("error", () => {});
			child.stdin.end(JSON.stringify(event));
		} catch {
			finish(null);
		}
	});
}

function filePath(input: any): string {
	const p = input?.path ?? input?.file_path ?? input?.filePath;
	return typeof p === "string" ? p : "";
}

function caller(adapter: string, ctx: any): { caller: string; role?: string } {
	if (adapter === "pi") return { caller: "main" }; // Pi has no subagents
	const kind = ctx?.agent?.kind;
	if (kind === "main") return { caller: "main" };
	if (kind === "sub") {
		const name = typeof ctx.agent.name === "string" ? ctx.agent.name : "";
		return { caller: "role", role: name.split(":").pop() || "role" };
	}
	return { caller: "unknown" };
}

export default function imprimatur(pi: any) {
	// oh-my-pi's extension API carries its schema library as `pi.zod`; Pi's does not.
	const adapter = pi && pi.zod !== undefined ? "omp" : "pi";
	process.env.IMPRIMATUR_AGENT = adapter;

	pi.on("tool_call", async (event: any, ctx: any) => {
		try {
			const tool = String(event?.toolName || "");
			const input = event?.input || {};
			const base = { cwd: ctx?.cwd || process.cwd(), ...caller(adapter, ctx) };
			let ev: Record<string, unknown> | null = null;
			if (tool === "bash") ev = { ...base, when: "before-shell", command: String(input.command || "") };
			else if (tool === "read")
				ev = { ...base, when: "before-read", path: filePath(input), offset: input.offset, limit: input.limit };
			else if (tool === "write")
				ev = { ...base, when: "before-write", path: filePath(input), content: String(input.content || "") };
			if (!ev) return undefined;
			const r = await dispatch(adapter, ev);
			if (r && r.block) return { block: true, reason: r.reason || "refused by an imprimatur check" };
		} catch {
			// fail open
		}
		return undefined;
	});

	pi.on("tool_result", async (event: any, ctx: any) => {
		try {
			if (event?.isError) return undefined;
			const tool = String(event?.toolName || "");
			const input = event?.input || {};
			const base = { cwd: ctx?.cwd || process.cwd(), ...caller(adapter, ctx) };
			let ev: Record<string, unknown> | null = null;
			if (tool === "write" || tool === "edit")
				ev = { ...base, when: "after-file-change", path: filePath(input), change: tool };
			else if (tool === "bash") ev = { ...base, when: "after-shell", command: String(input.command || "") };
			if (!ev) return undefined;
			const r = await dispatch(adapter, ev);
			const text = r ? [r.block ? r.reason : "", r.context].filter(Boolean).join("\n") : "";
			if (!text) return undefined;
			const content = Array.isArray(event.content) ? event.content : [];
			return { content: [...content, { type: "text", text }] };
		} catch {
			return undefined;
		}
	});
}
