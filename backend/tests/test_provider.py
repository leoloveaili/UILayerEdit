from base64 import b64encode
import json

import httpx
import pytest

from backend.providers import ArkProvider, OutcomeUnknown


def test_ark_image_request_uses_real_transparent_mode_and_preserves_bytes(tmp_path):
    source = tmp_path / "source.png"
    source.write_bytes(b"reference")
    returned = b"test image response bytes"
    observed = []

    def response(request):
        assert request.url.path == "/api/v3/images/generations"
        assert request.headers["authorization"] == "Bearer fixture-key"
        observed.append(json.loads(request.content))
        return httpx.Response(200, headers={"x-request-id": "fixture-request"},
                              json={"data": [{"b64_json": b64encode(returned).decode()}], "usage": {"generated_images": 1}})

    provider = ArkProvider("fixture-key", "vision", "seedream-fixture", 1, 2, 1)
    with httpx.Client(base_url=provider.client.base_url, headers=provider.client.headers,
                      transport=httpx.MockTransport(response)) as client:
        provider.client.close()
        provider.client = client
        item = provider.generate(source, "a single icon", False)
    assert item.data == returned
    assert item.request_id == "fixture-request" and item.usage["generated_images"] == 1
    assert observed[0]["background"] == "transparent" and observed[0]["output_format"] == "png"
    assert observed[0]["image"].startswith("data:image/png;base64,")


def test_ark_timeout_yields_unknown_with_one_request():
    calls = []

    def timeout(request):
        calls.append(request.url.path)
        raise httpx.ReadTimeout("fixture network timeout", request=request)

    provider = ArkProvider("fixture-key", "vision", "seedream-fixture", 1, 2, 1)
    with httpx.Client(base_url=provider.client.base_url, transport=httpx.MockTransport(timeout)) as client:
        provider.client.close()
        provider.client = client
        with pytest.raises(OutcomeUnknown):
            provider.post("images/generations", {})
    assert calls == ["/api/v3/images/generations"]


@pytest.mark.parametrize("image_api", ["edits", "seedream"])
def test_compatible_gateway_reference_and_chat(tmp_path, image_api):
    from backend.providers import CompatibleProvider

    base = "https://bridge.example.test:8080/bridgex/v1"
    adapter = CompatibleProvider("fixture-key","fixture-normalized-vision","Doubao-Seedream-5-5",2,3,1,
                                 base_url=base, image_api=image_api)
    source = tmp_path / "reference.png"
    source.write_bytes(b"reference-fixture")
    def respond(request):
        assert request.headers["authorization"] == "Bearer fixture-key"
        if request.url.path.endswith("/chat/completions"):
            assert str(request.url) == base + "/chat/completions"
            body = json.loads(request.content)
            assert body["model"] == "fixture-normalized-vision" and body["messages"][0]["content"][1]["image_url"]
            return httpx.Response(200, json={"choices":[{"message":{"content":"{}"}}]})
        if image_api == "edits":
            assert str(request.url) == base + "/images/edits"
            assert b'reference-fixture' in request.content and b'Doubao-Seedream-5-5' in request.content
            assert b'multipart/form-data' in request.headers["content-type"].encode()
        else:
            assert str(request.url) == base + "/images/generations"
            assert json.loads(request.content)["image"].startswith("data:image/png;base64,")
        return httpx.Response(200, headers={"x-request-id":"req1"}, json={"data":[{"b64_json":"YWJj"}]})
    adapter.client.close()
    with httpx.Client(base_url=base, headers={"Authorization":"Bearer fixture-key"},
                      transport=httpx.MockTransport(respond)) as adapter.client:
        assert adapter.analyze_screen(source, "test") == {}
        result = adapter.generate(source, "test", False)
        assert result.data == b"abc" and result.request_id == "req1"


def test_compatible_vision_compresses_large_opaque_input_at_original_size(tmp_path):
    from io import BytesIO
    from base64 import b64decode
    from PIL import Image
    from backend.providers import CompatibleProvider

    adapter = CompatibleProvider("key", "vision", "image", 1, 1, 1,
                                 base_url="https://bridge.example.test/v1", image_api="seedream")
    source = tmp_path / "screen.png"
    with Image.new("RGBA", (1100, 700), "white") as image:
        image.save(source, compress_level=0)
    def respond(request):
        uri = json.loads(request.content)["messages"][0]["content"][1]["image_url"]["url"]
        prefix, data = uri.split(",", 1)
        assert prefix == "data:image/jpeg;base64"
        rendered = b64decode(data)
        assert len(rendered) < source.stat().st_size
        with Image.open(BytesIO(rendered)) as image:
            assert image.size == (1100, 700)
        return httpx.Response(200, json={"choices":[{"message":{"content":"{}"}}]})
    adapter.client.close()
    with httpx.Client(base_url=adapter.client.base_url, transport=httpx.MockTransport(respond)) as adapter.client:
        assert adapter.analyze_screen(source, "Find the UI") == {}


@pytest.mark.parametrize("target", [
    "https://ark-acg-cn-beijing.tos-cn-beijing.volces.com/object?signature=example",
    "https://ark-acg-cn-beijing.tos-cn-beijing.volces.com.example.org/object",
    "https://ark-acg-cn-beijing.tos-cn-beijing.volces.com@127.0.0.1/object",
])
def test_compatible_seedream_downloads_only_signed_tos_images(tmp_path, monkeypatch, target):
    from backend.providers import CompatibleProvider, ProviderError

    ref = tmp_path / "reference.png"
    ref.write_bytes(b"fixture")
    adapter = CompatibleProvider("fixture-key", "vision", "Doubao-Seedream-5-5", 1, 1, 1,
                                 base_url="https://bridge.example.test/v1", image_api="seedream")
    def respond(request):
        body = json.loads(request.content)
        assert request.url.path == "/v1/images/generations"
        assert body["response_format"] == "url"
        assert body["size"] == "2048x2048" and body["background"] == "transparent"
        return httpx.Response(200, headers={"x-request-id":"fixture-id"}, json={"data":[{"url":target}]})
    downloaded = []
    def stream(method, url, **options):
        downloaded.append(str(url))
        assert method == "GET" and "headers" not in options and options["follow_redirects"] is False
        return httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, content=b"image-bytes"))).stream(method, url)
    monkeypatch.setattr(httpx, "stream", stream)
    adapter.client.close()
    with httpx.Client(base_url=adapter.client.base_url, transport=httpx.MockTransport(respond)) as adapter.client:
        if "signature=" in target:
            result = adapter.generate(ref, "fixture", False)
            assert result.data == b"image-bytes" and result.request_id == "fixture-id"
            assert downloaded == [target]
        else:
            with pytest.raises(ProviderError):
                adapter.generate(ref, "fixture", False)
            assert not downloaded


@pytest.mark.parametrize("finish_reason", ["stop", "length", None])
def test_streaming_gateway_review_uses_stream_and_requires_a_complete_verdict(tmp_path, finish_reason, monkeypatch):
    from backend.providers import CompatibleProvider, ProviderError, VisualReview, provider_request_id

    base = "https://gateway.example.invalid/v1"
    monkeypatch.setenv("GAMEUI_STREAMING_GATEWAY_URL", base)
    monkeypatch.setenv("GAMEUI_NORMALIZED_GROUNDING_MODEL", "fixture-normalized-vision")
    image = tmp_path / "sample.png"
    image.write_bytes(b"tiny-sample")
    adapter = CompatibleProvider("key", "fixture-normalized-vision", "image", 1, 1, 1,
                                 base_url=base, image_api="seedream")
    def respond(request):
        body = json.loads(request.content)
        assert body["stream"] and body["thinking"] == {"type": "disabled"}
        prompt = body["messages"][0]["content"][0]["text"]
        assert "空皮肤" in prompt and "图标或文字" in prompt and "槽底" in prompt
        assert "max_tokens" not in body
        chunks = [
            {"choices":[{"delta":{"reasoning_content":"This is not the verdict."}}]},
            {"choices":[{"delta":{"content":"{\"similarity\": 50,"}}]},
            {"choices":[{"delta":{"content":"\"reason\":\"ok\"}"}, "finish_reason":finish_reason}]},
            {"choices":[], "usage":{"total_tokens":20}},
        ]
        sse = "".join("data: "+json.dumps(chunk)+"\n\n" for chunk in chunks)
        if finish_reason is not None:
            sse += "data: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type":"text/event-stream","x-request-id":"req-stream"},
                              text=sse)
    adapter.client.close()
    token = provider_request_id.set(None)
    try:
        with httpx.Client(base_url=base, transport=httpx.MockTransport(respond)) as adapter.client:
            if finish_reason == "stop":
                assert adapter.review(image, image, "gem", False) == VisualReview(50, "ok")
            else:
                with pytest.raises(OutcomeUnknown if finish_reason is None else ProviderError):
                    adapter.review(image, image, "gem", False)
            assert provider_request_id.get() == "req-stream"
    finally:
        provider_request_id.reset(token)


def test_streaming_gateway_full_screen_has_explicit_completion_budget(tmp_path, monkeypatch):
    from backend.providers import CompatibleProvider

    endpoint = "https://gateway.example.invalid/v1"
    monkeypatch.setenv("GAMEUI_STREAMING_GATEWAY_URL", endpoint)
    monkeypatch.setenv("GAMEUI_NORMALIZED_GROUNDING_MODEL", "fixture-normalized-vision")
    adapter = CompatibleProvider("key", "fixture-normalized-vision", "image", 1, 1, 1,
                                 base_url=endpoint, image_api="seedream")
    source = tmp_path / "sample.png"
    source.write_bytes(b"sample")
    def respond(request):
        body = json.loads(request.content)
        assert body["stream"] and body["max_completion_tokens"] == 16384
        assert "max_tokens" not in body
        return httpx.Response(200,json={"choices":[{"message":{"content":"{}"}, "finish_reason":"stop"}]})
    adapter.client.close()
    with httpx.Client(base_url=endpoint, transport=httpx.MockTransport(respond)) as adapter.client:
        assert adapter.analyze_screen(source, "test") == {}


def test_stream_reports_first_answer_content_once():
    from backend.providers import CompatibleProvider, provider_progress

    class Stream:
        def iter_lines(self):
            yield 'data: {"choices":[{"delta":{"reasoning_content":"draft"}}]}'
            assert not updates
            yield 'data: {"choices":[{"delta":{"content":" "}}]}'
            assert not updates
            yield 'data: {"choices":[{"delta":{"content":"{"}}]}'
            assert updates == ["received"]
            yield 'data: {"choices":[{"delta":{"content":"}"},"finish_reason":"stop"}]}'
            assert updates == ["received"]
            yield "data: [DONE]"

    updates = []
    token = provider_progress.set(lambda: updates.append("received"))
    try:
        choice = CompatibleProvider.stream_vision_choice(Stream())
    finally:
        provider_progress.reset(token)
    assert choice["message"]["content"].strip() == "{}"


@pytest.mark.parametrize("content", [
    '\ufeff ```JSON\r\n{"assets":[{"id":"a",}], "layers":[],}\r\n```',
    '识别清单如下：\n｛"assets"：［｛"id"："a"｝］，"layers"：［］｝\n已完成。',
    [{"type": "text", "text": '{"assets":[{"id":"a"}],'}, {"type": "text", "text": '"layers":[]}'}],
    {"assets": [{"id": "a"}], "layers": []},
])
def test_vision_decodes_equivalent_json_formats(content):
    from backend.providers import provider_metrics

    adapter = ArkProvider("test", "vision", "image", 1, 1, 1)
    adapter.vision_choice = lambda *args, **kwargs: {"finish_reason": "stop", "message": {"content": content}}
    metrics = {}
    token = provider_metrics.set(metrics)
    try:
        assert adapter.vision("plan", limit=None) == {"assets": [{"id": "a"}], "layers": []}
        assert metrics["jsonRepairs"]
    finally:
        adapter.client.close()
        provider_metrics.reset(token)


@pytest.mark.parametrize(("content", "reason"), [
    ('{"assets":[],"layers":[]', "syntax"),
    ('{"assets":[],"assets":[{"id":"b"}],"layers":[]}', "duplicate_key"),
    ('{"assets":[],"layers":[]} {"assets":[],"layers":[]}', "ambiguous_envelope"),
    ('[{"assets":[],"layers":[]}]', "root_type"),
    ('{"assets":[],"layers":[],"value":NaN}', "invalid_number"),
])
def test_vision_records_unrecoverable_json_without_copying_model_text(content, reason):
    from backend.providers import ProviderError, provider_metrics

    adapter = ArkProvider("test", "vision", "image", 1, 1, 1)
    adapter.vision_choice = lambda *args, **kwargs: {"finish_reason": "stop", "message": {"content": content}}
    metrics = {}
    token = provider_metrics.set(metrics)
    try:
        with pytest.raises(ProviderError):
            adapter.vision("plan", limit=None)
        assert metrics["jsonIssue"]["reason"] == reason
        if reason == "syntax":
            assert metrics["jsonIssue"]["line"] == 1 and metrics["jsonIssue"]["column"] > 1
    finally:
        adapter.client.close()
        provider_metrics.reset(token)


def test_visual_json_preserves_original_ocr_text_during_syntax_normalization():
    from backend.vision_json import decode_vision_json

    original = '原句，保留［括号］和“引号”\n下一行'
    raw = '{"assets":[{"id":"a"} {"id":"b"}],"layers":[{"text":"' + original + '"},],}'
    plan, repairs = decode_vision_json(raw)
    assert plan["layers"][0]["text"] == original
    assert [row["id"] for row in plan["assets"]] == ["a", "b"]
    assert repairs == {"literal_control", "trailing_comma", "container_separator"}


@pytest.mark.parametrize("finish", ["stop", "length", None])
def test_streaming_gateway_disconnect_after_content_uses_only_a_confirmed_finish(tmp_path, finish, monkeypatch):
    from backend.providers import CompatibleProvider, VisionOutputLimit, provider_metrics

    endpoint = "https://gateway.example.invalid/v1"
    monkeypatch.setenv("GAMEUI_STREAMING_GATEWAY_URL", endpoint)
    monkeypatch.setenv("GAMEUI_NORMALIZED_GROUNDING_MODEL", "fixture-normalized-vision")

    class DroppedTail(httpx.SyncByteStream):
        def __iter__(self):
            delta = {"choices": [{"delta": {"content": '{"assets":[],"layers":[]}'}}]}
            yield ("data: " + json.dumps(delta) + "\n\n").encode()
            if finish:
                terminal = {"choices": [{"delta": {}, "finish_reason": finish}]}
                yield ("data: " + json.dumps(terminal) + "\n\n").encode()
            raise httpx.RemoteProtocolError("connection closed without final chunk")

    source = tmp_path / "source.png"
    source.write_bytes(b"sample")
    adapter = CompatibleProvider("test", "fixture-normalized-vision", "image", 1, 1, 1,
                                 base_url=endpoint, image_api="seedream")
    received = []

    def respond(request):
        received.append(request)
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=DroppedTail())

    metrics = {}
    marker = provider_metrics.set(metrics)
    adapter.client.close()
    try:
        with httpx.Client(base_url=endpoint, transport=httpx.MockTransport(respond)) as adapter.client:
            if finish == "stop":
                assert adapter.analyze_screen(source, "test") == {"assets": [], "layers": []}
            else:
                error = VisionOutputLimit if finish == "length" else OutcomeUnknown
                with pytest.raises(error):
                    adapter.analyze_screen(source, "test")
        assert len(received) == 1
        assert metrics["streamTailError"] == "RemoteProtocolError"
        assert metrics["responseBytes"] > 0
        if finish:
            assert metrics["finishReason"] == finish
        else:
            assert "finishReason" not in metrics
    finally:
        provider_metrics.reset(marker)
