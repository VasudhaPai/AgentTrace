from sandbox.codex_docker_mcp import handle


class StubShell:
    def __init__(self):
        self.calls = []

    def __call__(self, argv):
        self.calls.append(argv)
        return {"exit_code": 0, "output": "inside sandbox"}


def test_mcp_initializes_and_exposes_one_sandbox_shell_tool():
    shell = StubShell()
    initialized = handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}, shell)
    listed = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, shell)
    assert initialized["result"]["protocolVersion"] == "2024-11-05"
    assert [tool["name"] for tool in listed["result"]["tools"]] == ["sandbox_shell"]
    assert shell.calls == []


def test_mcp_tool_forwards_argv_only_to_host_shell_adapter():
    shell = StubShell()
    result = handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
        "name": "sandbox_shell", "arguments": {"argv": ["python", "-V"]}}}, shell)
    assert shell.calls == [["python", "-V"]]
    assert "inside sandbox" in result["result"]["content"][0]["text"]


def test_mcp_rejects_bad_command_without_calling_shell():
    shell = StubShell()
    result = handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {
        "name": "sandbox_shell", "arguments": {"argv": "python -V"}}}, shell)
    assert result["error"]["code"] == -32602
    assert shell.calls == []
