"""Fetch one checksum-pinned public GGUF into a local test directory."""
import hashlib
import os
import pathlib
import tempfile
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
TARGET = ROOT / 'SmolLM2-135M-Instruct-Q8_0.gguf'
URL = 'https://huggingface.co/bartowski/SmolLM2-135M-Instruct-GGUF/resolve/main/' + TARGET.name
SHA256 = '5a1395716f7913741cc51d98581b9b1228d80987a9f7d3664106742eb06bba83'


def verify(path):
    with open(path,'rb') as f:
        if f.read(4) != b'GGUF':
            raise ValueError('expected GGUF')
        f.seek(0)
        if hashlib.file_digest(f,'sha256').hexdigest() != SHA256:
            raise ValueError('checksum mismatch')
    print('verified', path.name, path.stat().st_size, SHA256)


def main():
    if TARGET.exists():
        verify(TARGET)
        return
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        file = pathlib.Path(tmp) / TARGET.name
        with urllib.request.urlopen(URL,timeout=40) as r, file.open('xb') as f:
            if r.status != 200 or not r.url.startswith('https://'):
                raise ValueError('bad response')
            while chunk := r.read(1024*1024):
                if f.tell() + len(chunk) > 155_000_000:
                    raise ValueError('size limit')
                f.write(chunk)
        verify(file)
        if not TARGET.exists():
            os.replace(file, TARGET)


if __name__ == '__main__':
    main()
