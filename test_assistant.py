"""The Assistant's own parts: the locked API key, the cost of an answer and the lookups it offers (no network)."""
import os
import tempfile
from types import SimpleNamespace

import main


def test_key_is_locked():
    main._ICON_CACHE = os.path.join(tempfile.mkdtemp(), "icons")
    assert main._chat_keys() == {}
    key, other = "sk-ant-" + "x" * 30, "y" * 30
    main._chat_save_key(main.CLAUDE, key)
    main._chat_save_key(main.CHAT_OTHER, other, "https://ai.example/v1")
    with open(main._chat_key_path(), "rb") as f:
        raw = f.read()
    assert key.encode() not in raw and other.encode() not in raw
    assert main._chat_keys() == {main.CLAUDE: {"key": key}, main.CHAT_OTHER: {"key": other, "url": "https://ai.example/v1"}}
    assert main._chat_url(main.CHAT_OTHER) == "https://ai.example/v1"
    main._chat_save_key(main.CHAT_OTHER, "")
    with open(main._chat_key_path(), "wb") as f:
        f.write(main._dpapi(key.encode(), True))  # how the first version kept it
    assert main._chat_keys() == {main.CLAUDE: {"key": key}}
    with open(main._chat_key_path(), "wb") as f:
        f.write(b"broken")
    assert main._chat_keys() == {}
    main._chat_save_key(main.CLAUDE, key)
    main._chat_save_key(main.CLAUDE, "")
    assert not os.path.exists(main._chat_key_path())


def test_cost():
    use = SimpleNamespace(input_tokens=1_000_000, output_tokens=1_000_000, cache_read_input_tokens=1_000_000, cache_creation_input_tokens=None)
    assert abs(main._chat_cost("claude-opus-5-6", use) - 24.2) < 1e-9 and abs(main._chat_cost("claude-sonnet-5-6", use) - 12.1) < 1e-9


def test_tools():
    assert len({t["name"] for t in main.CHAT_TOOLS}) == len(main.CHAT_TOOLS)
    for t in main.CHAT_TOOLS:
        assert t["description"] and set(t["input_schema"]["required"]) <= set(t["input_schema"]["properties"])


def test_keys_go_to_their_own_company():
    why, names = main._chat_key_problem, list(main.CHAT_PROVIDERS)
    claude, gpt, gemini, deepseek, router, own = names
    assert [p["url"].split("/")[2] for p in list(main.CHAT_PROVIDERS.values())[:-1]] == [
        "api.anthropic.com", "api.openai.com", "generativelanguage.googleapis.com", "api.deepseek.com", "openrouter.ai"]
    x = "x" * 30
    for provider, key in ((claude, "sk-ant-" + x), (gpt, "sk-proj-" + x), (gemini, "AIza" + x), (gemini, "AQ." + x), (deepseek, "sk-" + x), (router, "sk-or-v1-" + x)):
        assert why(provider, key) == "", (provider, why(provider, key))
    for provider, key in ((deepseek, "sk-ant-" + x), (gpt, "sk-or-v1-" + x), (claude, "sk-" + x), (claude, x), (router, "sk-ant-" + x), (gemini, "sk-" + x),
                          (gpt, "short"), (gpt, "sk-two words " + x)):
        assert why(provider, key), (provider, key)
    for url in ("https://ai.example/v1", "http://localhost:11434/v1", "http://127.0.0.1:1234/v1"):
        assert why(own, x, url) == "", url
    assert why(own, "", "http://localhost:11434/v1") == "" and why(own, "", "https://ai.example/v1")
    for url in ("", "http://ai.example/v1", "ftp://ai.example", "https://me:pw@ai.example/v1", "http://localhost.evil.example/v1", "file:///c:/x"):
        assert why(own, x, url), url


def test_streamed_pieces():
    msg, calls = {"role": "assistant", "content": ""}, []
    for d in ({"reasoning_content": "hm"}, {"reasoning_content": "m"}, {"content": "Hi"}, {"content": None},
              {"tool_calls": [{"index": 0, "id": "a", "function": {"name": "get_tasks", "arguments": ""}, "extra_content": {"google": {"thought_signature": "S"}}}]},
              {"tool_calls": [{"index": 0, "function": {"arguments": "{"}}]}, {"tool_calls": [{"index": 0, "function": {"arguments": "}"}}]},
              {"tool_calls": [{"index": 0, "id": "b", "function": {"name": "get_income", "arguments": "{}"}}]},  # Gemini numbers every call 0
              {"tool_calls": [{"index": 1, "id": "c", "function": {"name": "get_bosses", "arguments": "{}"}}]}):
        main._chat_part(msg, calls, d)
    assert msg == {"role": "assistant", "content": "Hi", "reasoning_content": "hmm"}
    assert [(c["call"]["id"], c["call"]["function"]["name"], c["call"]["function"]["arguments"]) for c in calls] == [
        ("a", "get_tasks", "{}"), ("b", "get_income", "{}"), ("c", "get_bosses", "{}")]
    assert calls[0]["call"]["extra_content"]["google"]["thought_signature"] == "S"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
