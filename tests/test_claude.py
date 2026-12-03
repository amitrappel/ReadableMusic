import json
from types import SimpleNamespace

from readablemusic import claude


class Client:
    asked = 0

    class messages:
        @staticmethod
        def create(**request):
            Client.asked += 1
            return SimpleNamespace(usage=SimpleNamespace(input_tokens=1000, output_tokens=100), stop_reason="end_turn",
                                   content=[SimpleNamespace(type="text", text='{"systems": []}')])


def request(text: str) -> list[dict]:
    image = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}}
    return [{"role": "user", "content": [image, {"type": "text", "text": text}]}]


def test_each_answer_is_kept_and_given_again_for_that_very_request_only(tmp_path):
    Client.asked = 0
    claude.record(tmp_path / "claude")
    try:
        got = claude.answer(Client, request("Count the systems."), {"type": "object"}, 100, what="count")
    finally:
        claude.record(None)
    kept, = (tmp_path / "claude").glob("count *.json")
    assert json.loads(kept.read_text(encoding="utf-8"))["asked"] == ["Count the systems."]
    assert claude.recorded(tmp_path / "claude", None, request("Count the systems."), {"type": "object"}, 100) == got
    assert claude.recorded(tmp_path / "claude", None, request("Count the staves."), {"type": "object"}, 100) \
        == (None, 0.0, "not recorded")
    assert Client.asked == 1


def test_a_run_restarted_with_reuse_is_given_its_kept_answers_without_asking(tmp_path):
    Client.asked = 0
    claude.record(tmp_path / "claude")
    try:
        first = claude.answer(Client, request("Count the systems."), {"type": "object"}, 100, what="count")
    finally:
        claude.record(None)
    claude.record(tmp_path / "claude", reuse=True)
    try:
        again = claude.answer(Client, request("Count the systems."), {"type": "object"}, 100, what="count")
        assert Client.asked == 1 and again == (first[0], 0.0, first[2])  # nothing paid the second time
        claude.answer(Client, request("Count the staves."), {"type": "object"}, 100, what="count")
        assert Client.asked == 2  # a request not kept is asked
    finally:
        claude.record(None)
    assert not claude.REUSE


def test_no_answer_is_kept_outside_a_run(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    claude.answer(Client, request("Count the systems."), {"type": "object"}, 100)
    assert not list(tmp_path.rglob("*.json"))
