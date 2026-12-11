from petorch.hook_settings import hooks_snippet


def test_snippet_shape():
    s = hooks_snippet(47823, "TOK", r"C:\py\python.exe", r"D:\x\s.py")["hooks"]
    assert set(s) == {"SessionStart", "UserPromptSubmit", "Notification", "Stop", "StopFailure",
                      "PermissionRequest", "PermissionDenied", "PostToolUse", "PostToolUseFailure", "SessionEnd"}
    assert "PreToolUse" not in s
    pr = s["PermissionRequest"][0]["hooks"][0]
    assert pr == {"type": "command", "command": r'"C:\py\python.exe" -I -S "D:\x\s.py" PermissionRequest 618',
                  "timeout": 620}
    assert all(h["hooks"][0]["type"] == "command" for v in s.values() for h in v)
    assert s["PostToolUse"][0]["matcher"] == "Bash"


def test_snippet_timeouts_and_quoting():
    s = hooks_snippet(1, "T", r"C:\a b\python.exe", r"D:\my dir\relay.py")["hooks"]
    assert s["SessionStart"][0]["hooks"][0]["command"] == r'"C:\a b\python.exe" -I -S "D:\my dir\relay.py"'
    assert s["Stop"][0]["hooks"][0]["command"] == r'"C:\a b\python.exe" -I -S "D:\my dir\relay.py" Stop 3'
    assert s["Stop"][0]["hooks"][0]["timeout"] == 5
    assert s["PostToolUseFailure"][0]["hooks"][0]["timeout"] == 5
    assert "matcher" not in s["Stop"][0]


def test_permission_timeout_follows_approval_timeout():
    s = hooks_snippet(1, "T", r"C:\py\python.exe", r"C:\py\s.py", approval_timeout_s=30)["hooks"]
    assert s["PermissionRequest"][0]["hooks"][0]["timeout"] == 50
