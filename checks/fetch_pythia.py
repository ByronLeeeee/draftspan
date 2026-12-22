"""Retrieve the fixed public GPT-NeoX example, without pickles or remote code."""
from pathlib import Path
import hashlib
import tempfile
import urllib.request

REV = "cf967c0a9a04383db6f7b1108d86b2962634b4ac"
ROOT = Path(__file__).resolve().parent / "pythia-14m"
FILES = {
    "config.json": (698, "d79c7e3f60eb0966575057b690330e3d6d4fcd5c"),
    "generation_config.json": (111, "59134f8bfb20c3e1fcb4365e72d1958a2ee4e3b9"),
    "tokenizer.json": (2114042, "eb39a3d940ed41b696b46287f39ba3b76aad03f6"),
    "tokenizer_config.json": (4834, "f4028db2dc43c02072d73bb93b4cdadf162588a3"),
    "special_tokens_map.json": (441, "7fb88369a36878182d8a7d1d9249cca0f6093b1a"),
    "model.safetensors": (28143920, "116a02532db461f91386a5b20f942ff2c8d4de7341e21b55caafc3d7b25f49a1"),
}


def check(file):
    size, expected = FILES[file.name]
    if file.stat().st_size != size:
        raise ValueError(f"bad size for {file.name}")
    if len(expected) == 64:
        with file.open("rb") as f:
            actual = hashlib.file_digest(f, "sha256").hexdigest()
    else:
        actual = hashlib.sha1(f"blob {size}\0".encode()+file.read_bytes(), usedforsecurity=False).hexdigest()
    if actual != expected:
        raise ValueError(f"bad file checksum for {file.name}")


def main():
    ROOT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        for name, (size, _) in FILES.items():
            dst = ROOT / name
            if not dst.exists():
                url = "https://huggingface.co/EleutherAI/pythia-14m/resolve/" + REV + "/" + name
                with urllib.request.urlopen(url, timeout=45) as r:
                    if not r.url.startswith("https://") or r.status != 200:
                        raise ValueError("unexpected response")
                    part = Path(temp) / name
                    part.write_bytes(r.read(size+1))
                check(part)
                part.rename(dst)
            check(dst)
            print("verified", name, size, flush=True)


if __name__ == "__main__":
    main()
