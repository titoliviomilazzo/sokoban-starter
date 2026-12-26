"""제출 코드 하나를 별도 프로세스에서 실행합니다. arena.py가 호출합니다."""

import importlib.util
import json
import os
import sys

# 제출 코드의 print가 통신 채널을 오염시키지 않도록 stdout을 분리한다.
channel = os.fdopen(os.dup(1), "w")
os.dup2(2, 1)


def send(message):
    channel.write(json.dumps(message) + "\n")
    channel.flush()


try:
    spec = importlib.util.spec_from_file_location("entry", sys.argv[1])
    entry = importlib.util.module_from_spec(spec)
    sys.modules["entry"] = entry
    spec.loader.exec_module(entry)
    send({"ready": True})
    for line in sys.stdin:
        request = json.loads(line)
        r, c = entry.choose_move(request["board"], request["stone"])
        send({"move": [int(r), int(c)]})
except Exception as exc:
    send({"error": f"{type(exc).__name__}: {exc}"[:300]})
