from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from threading import Event, Thread
import unittest

from l1_portable.batch import fanout
from l1_portable.probe import probe, summary
from l1_portable.chat import IncompleteStream, _parse, chat_batch


class Gate(unittest.TestCase):
    def test_first_and_order(self):
        second_started = Event()
        leader_ready = Event()
        def job(i, ready):
            if i == 0:
                leader_ready.set()
                ready()
                if not second_started.wait(3):
                    raise RuntimeError("deadlock")
            else:
                if not leader_ready.is_set():
                    raise RuntimeError("overtook leader")
                second_started.set()
                ready()
            return i*2
        result = fanout(5, job, mode="first", parallel=2)
        self.assertEqual(result.release, "first")
        self.assertEqual([x.value for x in result.items], [0, 2, 4, 6, 8])
        self.assertGreaterEqual(result.items[1].start_ms, result.items[0].first_ms)

    def test_complete_serial_direct(self):
        done = []
        def job(i, ready):
            ready()
            done.append(i)
            return i
        cohort = fanout(8, job, mode="complete")
        self.assertEqual(done[0], 0)
        self.assertEqual(cohort.release, "complete")
        self.assertGreaterEqual(cohort.items[1].start_ms, cohort.items[0].end_ms)
        done.clear()
        self.assertEqual(fanout(4, job, mode="serial").release, "serial")
        self.assertEqual(done, [0, 1, 2, 3])
        self.assertEqual(fanout(3, job).release, "direct")
        self.assertEqual(fanout(1, job, mode="first").release, "single")

    def test_timeout(self):
        follower = Event()
        def job(i, ready):
            if i == 0:
                if not follower.wait(3):
                    raise RuntimeError()
            else:
                follower.set()
            ready()
            return 1
        result = fanout(2, job, mode="first", wait_seconds=.02)
        self.assertEqual(result.release, "timeout")
        self.assertTrue(all(r.value == 1 for r in result.items))

    def test_failure_opens_gate(self):
        def job(i, ready):
            if not i:
                raise ValueError("do not print me")
            return i
        result = fanout(3, job, mode="first")
        self.assertEqual(result.release, "leader_error")
        self.assertEqual(result.items[0].error, "ValueError")
        self.assertNotIn("print me", repr(result))
        self.assertEqual(result.items[2].value, 2)

    def test_invalid_args(self):
        for opts in [dict(mode="foo"), dict(wait_seconds=-1), dict(parallel=0)]:
            with self.assertRaises(ValueError):
                fanout(3, None, **opts)
        for count in (0, 129):
            with self.assertRaises(ValueError):
                fanout(count, None)


def event(payload):
    return b"data: " + json.dumps(payload, ensure_ascii=False).encode() + b"\r\n\r\n"


def packet(delta, reason=None):
    return event({"choices": [{"delta": delta, "finish_reason": reason}]})


def reply(text="answer"):
    return (b": ping\n\n" + packet({"role": "assistant", "content": ""})
            + packet({"content": text}) + packet({}, "stop")
            + event({"choices": [], "timings": {"cache_n": 99}, "usage": {
                "prompt_tokens": 110, "completion_tokens": 10,
                "prompt_tokens_details": {"cached_tokens": 101}}})
            + b"data: [DONE]\r\n\r\n")


@contextmanager
def server():
    rows = []
    class Response(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return
        def do_POST(self):
            doc = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            rows.append((self.path, doc, self.headers.get("Authorization")))
            q = doc["messages"][-1]["content"]
            if isinstance(q, list):
                q = q[-1]["text"]
            if q.endswith("bad"):
                status, data = 401, b"private error"
            elif q.endswith("redirect"):
                status, data = 307, b"redirect"
            else:
                status, data = 200, reply(q[-1])
            self.send_response(status)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            if status == 307:
                self.send_header("Location", "/another-server")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    with ThreadingHTTPServer(("127.0.0.1", 0), Response) as s:
        th = Thread(target=s.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
        th.start()
        try:
            yield f"http://127.0.0.1:{s.server_port}/v1", rows
        finally:
            s.shutdown()
            th.join()


class Streaming(unittest.TestCase):
    def test_no_gate_on_role(self):
        first = []
        stream = io.BytesIO(reply("回答"))
        ans = _parse(stream, lambda: first.append(stream.tell()))
        self.assertEqual(len(first), 1)
        self.assertIn("回答".encode(), stream.getvalue()[:first[0]])
        self.assertEqual(ans.cached_tokens, 101)

    def test_reasoning_discarded(self):
        s = io.BytesIO(packet({"reasoning_content":"internal"}) + packet({"content":"result"}, "stop")
                       + event({"timings":{"cache_n":123}}) + b"data: [DONE]\n\n")
        seen = []
        ans = _parse(s, lambda: seen.append(s.tell()))
        self.assertEqual(ans.text, "result")
        self.assertEqual(ans.cached_tokens, 123)
        self.assertNotIn(b"result", s.getvalue()[:seen[0]])

    def test_missing_counters(self):
        ans = _parse(io.BytesIO(packet({"content":"ok"}, "length")+b"data: [DONE]\n\n"), lambda: None)
        self.assertIsNone(ans.cached_tokens)
        self.assertEqual(ans.finish, "length")

    def test_partial_or_tool_stream(self):
        for b in [b"", b"data: [DONE]\n\n", packet({"content":"x"}),
                  packet({"content":"x"}) + b"data: [DONE]\n\n",
                  packet({"tool_calls":[{}]}, "tool_calls"), event({"error":"private"}),
                  packet({"content":"x"}, "stop")]:
            with self.assertRaises(IncompleteStream):
                _parse(io.BytesIO(b), lambda: None)

    def test_live_local_protocol(self):
        with server() as (url, rows):
            args = dict(base_url=url, model="demo", material="example", mode="first")
            a = chat_batch(**args, questions=["bad", "问题一", "问题二", "redirect"],
                           api_key="test", system="test")
            self.assertEqual(a.release, "leader_error")
            self.assertEqual(len(rows), 4)
            self.assertTrue(all(k == "Bearer test" and path == "/v1/chat/completions"
                                for path, _, k in rows))
            for _, doc, _ in rows:
                self.assertTrue(doc["messages"][-1]["content"].startswith("example\n\n"))
            self.assertEqual([r.value.text if r.value else r.error for r in a.items],
                             ["http_401", "一", "二", "http_307"])
            b = chat_batch(**args, questions=["A", "B"], profile="ninfer", usage=False)
            self.assertEqual(b.release, "first")
            self.assertEqual([r.value.text for r in b.items], ["A", "B"])
            self.assertNotIn("stream_options", rows[-1][1])
            self.assertIsNone(rows[-1][2])
            self.assertEqual(rows[-1][1]["messages"][-1]["content"][0],
                             {"type": "text", "text": "example",
                              "prompt_cache_breakpoint": {"mode":"explicit"}})

    def test_synthetic_probe(self):
        with server() as (url, reqs):
            result = probe(base_url=url, model="demo", rows=6, count=2, rounds=1)
        self.assertEqual(len(reqs), 8)
        self.assertEqual(len({r[1]["messages"][-1]["content"].splitlines()[0] for r in reqs}), 4)
        self.assertTrue(result["summary"]["comparable_volume"])
        self.assertNotIn('"text"', json.dumps(result))
        self.assertNotIn("Record ", json.dumps(result))
        rows = result["records"]
        rows[0]["items"][1]["value"]["output_tokens"] = 1
        self.assertIsNone(summary(rows)["fastest_observed"])
        rows[0]["items"][1]["value"]["output_tokens"] = None
        self.assertIsNone(summary(rows)["fastest_observed"])

    def test_untrusted_endpoints(self):
        for url in ["http://example.org/v1", "ftp://127.0.0.1/v1",
                    "https://a:b@127.0.0.1", "https://127.0.0.1/v1?redirect=a"]:
            with self.assertRaises(ValueError):
                chat_batch(base_url=url, model="demo", material="x", questions=["q"])
