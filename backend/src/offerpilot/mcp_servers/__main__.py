"""CLI: python -m offerpilot.mcp_servers [--stdio]

Default: print capabilities + smoke call.
--stdio: MCP JSON-RPC over stdin/stdout.
"""

from __future__ import annotations

import json
import sys

from offerpilot.mcp_servers.host import demo_smoke, list_capabilities


def main(argv: list[str] | None = None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--stdio" in args:
        from offerpilot.mcp_servers.stdio import serve_stdio

        serve_stdio()
        return

    caps = list_capabilities()
    print("=== offerpilot-mcp capabilities ===")
    print(
        json.dumps(
            {
                "tools": [t["name"] for t in caps["tools"]],
                "resources": [r["uri"] for r in caps["resources"]],
                "prompts": [p["name"] for p in caps["prompts"]],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    print("=== smoke ===")
    print(json.dumps(demo_smoke(), ensure_ascii=False, indent=2))
    print("hint: python -m offerpilot.mcp_servers --stdio")


if __name__ == "__main__":
    main()
