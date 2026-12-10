"""The Pi package manifest, generated from pipeline.json and adapter.json.

build(root, pipeline, adapter, read) -> ({"package.json": content}, missing_notes)

package.json makes the plugin folder a Pi package: the skills and one extension
(adapters/pi/extension.ts). oh-my-pi reads the same file (`omp ?? pi`), so it loads the same
extension. No "type" field: the plugin's other JavaScript keeps its own module type. Called by
scripts/build_adapters.py; never edit the output.
"""
import json


def build(root, pipeline, adapter, read):
    plugin = pipeline["plugin"]
    keywords = list(plugin.get("keywords", []))
    keywords += [k for k in adapter["package"].get("keywords", []) if k not in keywords]
    pkg = {"name": plugin["name"], "version": plugin["version"], "description": plugin["description"],
           "license": plugin.get("license"), "keywords": keywords, "private": True}
    if plugin.get("author"):
        pkg["author"] = plugin["author"]
    pkg["pi"] = adapter["package"]["pi"]
    pkg = {k: v for k, v in pkg.items() if v is not None}
    return {adapter["manifest"]: json.dumps(pkg, indent=2, ensure_ascii=False) + "\n"}, []
