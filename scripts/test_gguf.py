"""Exercise the released CLI and an independently built upstream GGUF reader."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import struct
import subprocess
import tempfile

MODEL_SHA = "66967fbece6dbe97886593fdbb73589584927e29119ec31f08090732d1861739"
TENSOR = "blk.0.attn_q.weight"


def string(text):
    data = text.encode()
    return struct.pack("<Q", len(data)) + data


def fixture(type_id, data, elements):
    header = b"GGUF" + struct.pack("<IQQ", 3, 1, 1)
    header += string("general.alignment") + struct.pack("<II", 4, 64)
    header += string("weights") + struct.pack("<IQQIQ", 2, 32, elements // 32, type_id, 0)
    return header + bytes(-len(header) % 64) + data


def compare(tool, oracle, path, tensor, count):
    output = subprocess.check_output([tool, path, tensor])
    reference = subprocess.check_output([oracle, path, tensor])
    if output != reference or len(output) != count * 4:
        raise ValueError(f"output mismatch: {path.name}")
    return {"values": count, "f32le_sha256": hashlib.sha256(output).hexdigest()}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("tool")
    cli.add_argument("oracle")
    cli.add_argument("model", type=Path)
    args = cli.parse_args()
    if hashlib.sha256(args.model.read_bytes()).hexdigest() != MODEL_SHA:
        raise ValueError("model hash differs from reference")
    results = {TENSOR: compare(args.tool, args.oracle, args.model, TENSOR, 82944)}
    rng = random.Random(647)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "tensor.gguf"
        for name, code, width in [("q4_0",2,18),("q4_1",3,20),("q5_0",6,22),("q5_1",7,24),("q8_0",8,34)]:
            count = 1031  # crosses the CLI streaming boundary
            payload = bytearray(rng.randbytes(width * count))
            for start in range(0, len(payload), width):
                for off in ([0,2] if code in (3,7) else [0]):
                    bits = int.from_bytes(payload[start+off:start+off+2],"little")
                    if bits & 0x7c00 == 0x7c00:
                        payload[start+off:start+off+2] = (bits ^ 0x0400).to_bytes(2,"little")
            packed = fixture(code, payload, count * 32)
            path.write_bytes(packed + bytes(-len(packed) % 64))
            results[name] = compare(args.tool, args.oracle, path, "weights", count * 32)
        for data, tensor in [(packed[:-1],"weights"),(packed,"missing"),(b"GGUF","weights")]:
            path.write_bytes(data)
            proc = subprocess.run([args.tool,path,tensor],capture_output=True)
            if not proc.returncode or proc.stdout:
                raise ValueError("malformed descriptor not rejected before output")
    print(json.dumps(results,indent=2))


if __name__ == "__main__":
    main()
