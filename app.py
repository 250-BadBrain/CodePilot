import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.error import HTTPError

from engine import MODES, solve
from provider import chat_url, model_call
from tasks import Task, answers, tasks

busy = Lock()


def make_server(bank, live, port):
    session = os.environ if live else None

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            # Request paths and error details can contain user-supplied data.
            pass

        def send(self, kind, content):
            self.send_response(200)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            if self.path == "/":
                self.send("text/html", Path(__file__).with_name("index.html").read_bytes())
            elif self.path == "/sample":
                self.send("application/json", Path(__file__).with_name("sample.json").read_bytes())
            elif self.path == "/config":
                self.send(
                    "application/json",
                    json.dumps(
                        {
                            "live": session is not None,
                            "model": session["CODEPILOT_MODEL"]
                            if session
                            else "deepseek-v4.1-flash-1017",
                            "editable": not live,
                            "modes": MODES,
                            "tasks": {k: [v.title, v.spec] for k, v in bank.items()},
                        }
                    ).encode(),
                )
            else:
                self.send_error(404)

        def do_POST(self):
            nonlocal session
            local = f"127.0.0.1:{self.server.server_port}"
            if (
                self.path not in ("/run", "/connect", "/disconnect")
                or self.headers.get("Host") != local
                or self.headers.get("Origin") != "http://" + local
            ):
                return self.send_error(403)
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8192 or self.headers.get("Content-Type") != "application/json":
                return self.send_error(400)
            if not busy.acquire(False):
                return self.send_error(409)
            try:
                data = json.loads(self.rfile.read(size))
                if self.path in ("/connect", "/disconnect"):
                    if live:
                        return self.send_error(403)
                    if self.path == "/disconnect":
                        session = None
                        return self.send("application/json", b"{}")
                    try:
                        url = chat_url(data["url"])
                        token = data["token"].strip().removeprefix("Bearer ").strip()
                        model = data["model"].strip()
                        if (
                            not url.startswith("https://")
                            or not model
                            or not token
                            or not all(33 <= ord(c) <= 126 for c in token)
                        ):
                            raise ValueError()
                        candidate = {
                            "CODEPILOT_MODEL": model,
                            "CODEPILOT_BASE_URL": url,
                            "CODEPILOT_API_KEY": token,
                        }
                        _, usage = model_call("Planner", "仅回复 OK。", lambda _: None, candidate)
                    except HTTPError as error:
                        reason = {
                            401: "检查 API Key",
                            403: "检查模型授权与区域",
                            404: "检查接口路径和模型名",
                            429: "检查配额或稍后重试",
                        }.get(error.code, "请检查模型名称及服务配置")
                        result = {"error": f"HTTP {error.code}，{reason}"}
                    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
                        result = {
                            "error": "连接失败，请检查 HTTPS 地址、网络及 Chat Completions 响应格式。"
                        }
                    else:
                        session = candidate
                        result = {"tokens": usage["total_tokens"]}
                    return self.send("application/json", json.dumps(result).encode())
                if data.get("live", False) != (session is not None):
                    return self.send_error(409)
                key, mode = data["key"], data["mode"]
                if mode not in MODES:
                    return self.send_error(400)
                if key == "custom" and session:
                    cases = data["cases"]
                    if not 2 <= len(cases) <= 16 or not all(
                        len(x) == 2 and isinstance(x[0], list) for x in cases
                    ):
                        return self.send_error(400)
                    task = Task(
                        "自由任务", data["spec"], [x[0] for x in cases[:-1]], [cases[-1][0]]
                    )
                    answers[key] = [x[1] for x in cases]
                else:
                    task = bank[key]
                self.send("application/x-ndjson", b"")

                def push(event):
                    self.wfile.write((json.dumps(event) + "\n").encode())

                try:
                    result = solve(key, task, mode, session is not None, push, settings=session)
                    push({"result": result})
                except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError) as e:
                    push({"error": type(e).__name__ + "，请检查模型接口、凭据和返回格式"})
            except (KeyError, ValueError, TypeError):
                self.send_error(400)
            finally:
                busy.release()

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--gcah", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--bench", action="store_true")
    parser.add_argument("--repeat", type=int, default=1, choices=range(1, 11))
    parser.add_argument("--limit", type=int, help="number of benchmark tasks")
    parser.add_argument("--stream", action="store_true")
    parser.add_argument("--tools", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.live and not all(os.getenv("CODEPILOT_" + x) for x in ("BASE_URL", "MODEL", "API_KEY")):
        parser.error("需要设置 CODEPILOT_BASE_URL、CODEPILOT_MODEL、CODEPILOT_API_KEY")
    bank = tasks(args.gcah)
    if args.stream:
        os.environ["CODEPILOT_STREAM"] = "1"
    if args.tools:
        os.environ["CODEPILOT_TOOLS"] = "1"
    if args.bench:
        from benchmark import benchmark

        if args.limit is not None:
            if not 1 <= args.limit <= len(bank):
                parser.error("limit 超出题库范围")
            bank = dict(list(bank.items())[: args.limit])
        benchmark(bank, args.live, args.repeat)
    else:
        server = make_server(bank, args.live, args.port)
        print(f"CodePilot http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
