"""The oh-my-pi adapter, generated from pipeline.json and adapter.json.

build(root, pipeline, adapter, read) -> ({relative path: content}, missing_notes):

  .omp-plugin/plugin.json   the plugin's metadata and its MCP server inline (adapter.json →
                            mcp_servers), ${OMP_PLUGIN_ROOT} left for oh-my-pi to fill in

oh-my-pi reads an MCP server from this file before the Claude Code manifest and .mcp.json, so
the server reaches oh-my-pi without reaching Claude Code. Everything else it loads as it finds
it: the extension through package.json, the skills, and the Claude Code adapter's agents/*.md.
Called by scripts/build_adapters.py; never edit the output.
"""
import json


def build(root, pipeline, adapter, read):
    meta = {k: pipeline["plugin"][k] for k in adapter["manifest_fields"] if k in pipeline["plugin"]}
    meta["mcpServers"] = adapter["mcp_servers"]
    return {adapter["manifest"]: json.dumps(meta, indent=2, ensure_ascii=False) + "\n"}, []
