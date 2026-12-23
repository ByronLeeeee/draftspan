from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
import io
from pathlib import Path
import subprocess
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

from l1_portable import probe
from l1_portable.batch import fanout
from l1_portable.chat import IncompleteStream, _parse, chat_batch
from l1_portable.draft import Lookup, _bucket, _buckets
from test_batch import event, packet, server

DONE = b"data: [DONE]\n\n"


class Compatibility(unittest.TestCase):
    def test_filtered_and_reasoning_only(self):
        for field in ("reasoning", "reasoning_content"):
            ready = []
            response = _parse(io.BytesIO(packet({field: "private"}, "length") + DONE),
                              lambda: ready.append(1))
            self.assertEqual((response.text, response.finish, ready), ("", "length", [1]))
        for text in ("", "part"):
            response = _parse(io.BytesIO(packet({"content": text}, "content_filter") + DONE),
                              lambda: None)
            self.assertEqual((response.text, response.finish), (text, "content_filter"))

    def test_usage_repeats_finish(self):
        data = packet({"content": "answer"}, "stop") + event({
            "choices": [{"delta": {}, "finish_reason": "stop"}],
            "usage": {"completion_tokens": 5}})
        ans = _parse(io.BytesIO(data + DONE), lambda: None)
        self.assertEqual((ans.text, ans.output_tokens), ("answer", 5))

    def test_bad_termination(self):
        start = packet({"content": "x"}, "stop")
        for delta, reason in [({}, "length"), ({"content": "x"}, "stop"),
                              ({"reasoning": "x"}, "stop"), ({"tool_calls": [{}]}, "stop")]:
            data = start + event({"choices": [{"delta": delta, "finish_reason": reason}],
                                  "usage": {"completion_tokens": 4}})
            with self.assertRaises(IncompleteStream):
                _parse(io.BytesIO(data + DONE), lambda: None)
        for data in (packet({}, "stop"), packet({"reasoning": 3}, "length"),
                     packet({"content": "ok"}, "unknown"), packet({"reasoning_content": "x"})):
            with self.assertRaises(IncompleteStream):
                _parse(io.BytesIO(data + DONE), lambda: None)

    def test_invalid_keys_rejected_before_launch(self):
        with patch("l1_portable.chat.fanout") as launch:
            for key in ("test密", "a\nb", "a\x00b"):
                with self.assertRaisesRegex(ValueError, "^invalid credential$"):
                    chat_batch(base_url="https://example.org", model="x", material="x",
                               questions=["q"], api_key=key)
            launch.assert_not_called()

    def test_probe_excludes_unanswered_and_filtered(self):
        with server() as (url, _):
            rows = probe.probe(base_url=url, model="demo", rows=6, count=2, rounds=1)["records"]
        value = rows[0]["items"][0]["value"]
        for has_text, finish in [(False, "length"), (True, "content_filter")]:
            value.update(has_text=has_text, finish=finish)
            self.assertIsNone(probe.summary(rows)["fastest_observed"])

    def test_utf8_output(self):
        from l1_portable._cli import write_json
        buf = io.BytesIO()
        with patch("sys.stdout", buffer=buf):
            write_json({"name": "测试"})
        self.assertIn("测试".encode("utf-8"), buf.getvalue())

    def test_probe_io_failure(self):
        err = io.StringIO()
        with patch("sys.argv", ["probe", "--base-url", "https://example.org", "--model", "x"]), \
                patch.object(probe, "probe", return_value={}), \
                patch.object(probe, "write_json", side_effect=OSError("sensitive")), \
                redirect_stderr(err), self.assertRaises(SystemExit) as exc:
            probe.main()
        self.assertEqual(exc.exception.code, 2)
        self.assertNotIn("sensitive", err.getvalue())

    def test_duplicate_ready(self):
        def job(i, ready):
            if i == 0:
                barrier = Barrier(8, timeout=5)
                def call(_):
                    barrier.wait()
                    ready()
                with ThreadPoolExecutor(8) as pool:
                    list(pool.map(call, range(8)))
            return i
        batch = fanout(2, job, mode="first")
        self.assertEqual(batch.release, "first")
        self.assertIsNone(batch.items[0].error)
        self.assertLessEqual(batch.items[0].first_ms, batch.release_ms)


class Portability(unittest.TestCase):
    def test_header_payload(self):
        root = Path(__file__).resolve().parents[1]
        patches = sorted((root / "patches").glob("llama.cpp-*-l1.patch"))
        self.assertTrue(patches)
        for source in patches:
            with self.subTest(patch=source.name), tempfile.TemporaryDirectory() as tmp:
                subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)
                subprocess.run(["git", "-c", "core.autocrlf=false", "apply",
                                "--include=common/l1_lookup.hpp", str(source)], cwd=tmp, check=True)
                self.assertEqual((Path(tmp) / "common/l1_lookup.hpp").read_bytes(),
                                 (root / "include/l1_lookup.hpp").read_bytes())

    def test_prompt_limit(self):
        with self.assertRaisesRegex(ValueError, "uint32"):
            Lookup(range(1 << 32))
        with patch("l1_portable.draft._UINT32_MAX", 4):
            with self.assertRaises(ValueError):
                Lookup(iter(range(5)))

    def test_vector_buckets_match_scalar(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("optional NumPy acceleration")
        ids = tuple((i * 1234567) & 0xffffffff for i in range(8192))
        expected = [_bucket(ids[i-8:i]) for i in range(8, len(ids))]
        self.assertEqual(list(_buckets(ids)), expected)
        with patch.dict("sys.modules", {"numpy": None}):
            self.assertEqual(list(_buckets(ids)), expected)

    def test_prepared_index(self):
        self.assertEqual(_bucket(range(8)), 46928)
        a, b = Lookup(range(1024)), Lookup(range(1024))
        a.prepare_index()
        heads = a._heads
        a.prepare_index()
        self.assertIs(a._heads, heads)
        for item in (a, b):
            item.commit(range(8))
        self.assertEqual(a.propose(7), b.propose(7))
