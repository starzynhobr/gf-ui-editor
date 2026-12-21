import sys

if "--mcp" in sys.argv[1:]:
    # Servidor MCP (stdio) para agentes de código: não carrega a interface (Qt/WebView).
    from .mcp import main as mcp_main

    raise SystemExit(mcp_main())

from .app import main

raise SystemExit(main())
