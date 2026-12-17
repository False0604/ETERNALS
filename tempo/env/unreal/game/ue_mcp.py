"""Small client for the Unreal Editor MCP server (port 8000), used to run Python in the open editor.

    python ue_mcp.py list            top-level tools
    python ue_mcp.py run script.py   run a script through PythonScriptingTools.execute_python

The script returns its last expression; print() goes to the Output Log, not the result.
"""
import json, sys, urllib.request
URL = "http://127.0.0.1:8000/mcp"
def _post(body, sid=None):
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if sid: h["Mcp-Session-Id"] = sid
    r = urllib.request.urlopen(urllib.request.Request(URL, json.dumps(body).encode(), h), timeout=600)
    return r.headers.get("Mcp-Session-Id"), r.read().decode()
def session():
    sid, _ = _post({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"cli","version":"1"}}})
    try: _post({"jsonrpc":"2.0","method":"notifications/initialized"}, sid)
    except Exception: pass
    return sid
def call(name, args, sid=None):
    sid = sid or session()
    _, out = _post({"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":name,"arguments":args}}, sid)
    return out
if __name__ == "__main__":
    if sys.argv[1] == "list":
        sid = session(); _, out = _post({"jsonrpc":"2.0","id":2,"method":"tools/list"}, sid)
        d = json.loads(out)
        for t in d["result"]["tools"]: print(t["name"], "|", t.get("description","")[:150].replace("\n"," "))
    elif sys.argv[1] == "py":
        code = open(sys.argv[2], encoding="utf-8").read()
        print(call(sys.argv[3] if len(sys.argv)>3 else "execute_python", {"code": code}))

PY = "editor_toolset.toolsets.python_scripting.PythonScriptingTools.execute_python"
def run(code, sid=None):
    out = call("call_tool", {"toolset_name": "editor_toolset.toolsets.python_scripting.PythonScriptingTools", "tool_name": "execute_python", "arguments": {"script": {"content": code, "language": "Python"}}}, sid)
    d = json.loads(out)
    try:
        return "\n".join(c.get("text","") for c in d["result"]["content"])
    except Exception:
        return out
if __name__ == "__main__" and sys.argv[1] == "run":
    print(run(open(sys.argv[2], encoding="utf-8").read()))
