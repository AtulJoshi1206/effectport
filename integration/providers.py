"""Exercise installed provider clients using isolated HTTP fixtures and count calls."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
from time import perf_counter

import openai
from google import genai
from effectport.models import openai_ranker, gemini_ranker


class API(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.server.calls.append(self.path)
        if self.path == "/v1/embeddings":
            vector = [1., 0.] if body["input"] == "amount" else [0., 1.]
            payload = {"object":"list", "data":[{"object":"embedding","embedding":vector,"index":0}],
                       "model":"fixture", "usage":{"prompt_tokens":1,"total_tokens":1}}
        elif self.path.endswith(":batchEmbedContents"):
            text = body["requests"][0]["content"]["parts"][0]["text"]
            payload = {"embeddings":[{"values":[1., 0.] if text == "amount" else [0., 1.]}]}
        else:
            return self.send_error(404)
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)


with ThreadingHTTPServer(("127.0.0.1", 0), API) as server:
    server.calls = []
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    with openai.OpenAI(api_key="fixture", base_url=url+"/v1", max_retries=0) as first, \
         genai.Client(api_key="fixture", vertexai=False, http_options={"base_url":url}) as second:
        for build, client in ((openai_ranker, first), (gemini_ranker, second)):
            for size in [0, 128]:
                server.calls.clear()
                rank = build(client, model="fixture", cache_size=size)
                start = perf_counter()
                for _ in range(10):
                    assert rank("amount", ["state","amount"]) == ["amount","state"]
                print(build.__name__, size, len(server.calls), perf_counter()-start)
                assert len(server.calls) == (2 if size else 30)
    server.shutdown()
