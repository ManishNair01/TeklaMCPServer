"""Simple test client to interact with Tekla MCP Server."""

import asyncio
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def test_mcp_server():
    """Test the MCP server by listing available tools."""
    
    server_params = StdioServerParameters(
        command=r"D:\VS\TeklaMCPServer\.venv\Scripts\python.exe",
        args=["mcp_server.py"],
        env=None
    )
    
    print("Connecting to Tekla MCP Server...")
    
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            # Initialize the session
            await session.initialize()
            
            # List available tools
            print("\n" + "="*60)
            print("Available Tekla Tools:")
            print("="*60)
            
            tools = await session.list_tools()
            
            for i, tool in enumerate(tools.tools, 1):
                print(f"\n{i}. {tool.name}")
                print(f"   {tool.description}")
            
            print("\n" + "="*60)
            print(f"Total: {len(tools.tools)} tools available")
            print("="*60)


if __name__ == "__main__":
    try:
        asyncio.run(test_mcp_server())
    except KeyboardInterrupt:
        print("\n\nTest client stopped.")
    except Exception as e:
        print(f"\n\nError: {e}")
        import traceback
        traceback.print_exc()
