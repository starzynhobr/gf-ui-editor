import sys

if __name__ == "__main__":
    if "--mcp" in sys.argv[1:]:
        # Servidor MCP (stdio) para agentes de código: não carrega a interface (Qt/WebView).
        from gf_ui_editor.mcp import main as mcp_main

        raise SystemExit(mcp_main())
    from gf_ui_editor.app import main

    raise SystemExit(main())
