"""Exercise the real SDK at a local HTTP boundary, without model inference."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from openai import BadRequestError
import pytest

from src.agent.llm import LLMClient


@pytest.fixture
def client_http():
    servers=[]
    def start(boundary):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                status,result=boundary(self.path,body)
                data=json.dumps(result).encode()
                self.send_response(status)
                self.send_header("Content-Type","application/json")
                self.send_header("Content-Length",str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            def log_message(self,*args):
                pass
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        servers.append((server,thread))
        return LLMClient(f"http://127.0.0.1:{server.server_port}/v1","m")
    yield start
    for server,thread in servers:
        server.shutdown()
        server.server_close()
        thread.join()


def test_client_serializes_opt_in_response_format_and_preserves_reasoning_usage(client_http):
    payloads=[]
    def boundary(path,body):
        payloads.append(body)
        return 200,{"id":"req-1","object":"chat.completion","created":0,"model":"m",
            "choices":[{"index":0,"finish_reason":"stop","message":{"role":"assistant","content":"{}","reasoning":"hidden"}}],
            "usage":{"prompt_tokens":9,"completion_tokens":8,"total_tokens":17,"completion_tokens_details":{"reasoning_tokens":3}}}
    client=client_http(boundary)
    fmt={"type":"json_schema","json_schema":{"name":"test","schema":{"type":"object"}}}
    result=client.chat([{"role":"user","content":"x"}],thinking=True,response_format=fmt)
    client.chat([{"role":"user","content":"x"}])
    assert payloads[0]["response_format"]==fmt and "response_format" not in payloads[1]
    assert payloads[0]["chat_template_kwargs"]=={"enable_thinking":True}
    assert result["reasoning_tokens"]==3 and result["request_id"]=="req-1"


def test_schema_http400_is_visible_without_unconstrained_fallback(client_http):
    payloads=[]
    def boundary(path,body):
        payloads.append(body)
        return 400,{"error":{"message":"schema unsupported","type":"BadRequestError"}}
    client=client_http(boundary)
    with pytest.raises(BadRequestError):
        client.chat([],response_format={"type":"json_schema","json_schema":{"name":"p","schema":{}}})
    assert len(payloads)==1
