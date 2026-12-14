"""Print part of the probe's dump as GitHub notices (a step shows at most 10)."""
import sys

text = open(sys.argv[1], encoding="utf-8").read()
step = int(sys.argv[2])
size = 20000
chunks = [text[i:i + size] for i in range(0, len(text), size)]
for n in range(step * 10, min(len(chunks), step * 10 + 10)):
    body = chunks[n].replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::notice title=probe {n + 1} of {len(chunks)}::{body}")
