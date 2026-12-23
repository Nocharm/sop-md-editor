"""못된 자식 진입점 — worker가 `-c … from tests.word.worker_children import main`으로 띄운다. 어떻게 못되게 구는지는 요청의 layout이(사본을 바라는 요청이면 target의 함수 이름이) 정하고, file_name은 pid를 적을 파일 경로다."""

import json
import os
import subprocess
import sys
import time

from app.word import child, wire


def hang() -> None:
    while True:
        time.sleep(60)


def send(fd: int, status: int, meta: bytes, count: int, blobs: list[bytes] | None = None, *, magic: bytes = wire.RESPONSE_MAGIC) -> None:
    child._write_all(fd, wire.RESPONSE_HEAD.pack(magic, status, len(meta), count))
    child._write_all(fd, meta)
    for blob in blobs or []:
        child._write_all(fd, blob)


def draft_meta(images: list[dict[str, object]]) -> bytes:
    document = {"layout": "ko_only", "layout_origin": "read", "sources": [], "meta": [], "report": [], "images": images, "icons": [], "counts": []}
    return json.dumps(document).encode()


def image(size: object) -> dict[str, object]:
    return {"asset_id": "a-1", "sha256": "0" * 64, "kind": "png", "width_mm": 1.0, "block_ids": [], "size": size}


def grandchild(out: int, pid_file: str, *, answer: bool, then_exit: bool) -> None:
    """응답 파이프의 쓰는 끝을 손자(잠만 잔다)가 쥔다 — 자식이 끝나도 부모의 EOF는 오지 않는다. 손자의 pid는 파일에 적는다."""
    holder = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(300)"], stdout=out)  # noqa: S603 -- 시험용
    with open(pid_file, "w", encoding="utf-8") as handle:
        handle.write(f"{os.getpid()} {holder.pid}")
    if answer:
        send(out, wire.STATUS_OK, draft_meta([]), 0)
    if not then_exit:
        hang()


def main() -> None:
    config, _data = child._read_request(0)
    mode, pid_file = str(config.get("layout", config["target"][1])), str(config.get("file_name", ""))  # type: ignore[index]
    out = os.dup(1)
    child._silence()
    behaviours = {
        "never_answer": hang,
        "exit_without_answer": lambda: os._exit(3),
        "grandchild_then_answer": lambda: grandchild(out, pid_file, answer=True, then_exit=True),
        "grandchild_then_die_silently": lambda: grandchild(out, pid_file, answer=False, then_exit=True),
        "grandchild_then_hang": lambda: grandchild(out, pid_file, answer=False, then_exit=False),
        "stall_after_head": lambda: (send(out, wire.STATUS_OK, draft_meta([image(100)]), 1), hang()),
        "stall_inside_meta": lambda: (child._write_all(out, wire.RESPONSE_HEAD.pack(wire.RESPONSE_MAGIC, wire.STATUS_OK, 1000, 0) + b"{"), hang()),
        "lie_bigger_blob": lambda: (send(out, wire.STATUS_OK, draft_meta([image(10_000_000)]), 1), hang()),
        "negative_size": lambda: send(out, wire.STATUS_OK, draft_meta([image(-1)]), 1),
        "bool_size": lambda: send(out, wire.STATUS_OK, draft_meta([image(True)]), 1),
        "float_size": lambda: send(out, wire.STATUS_OK, draft_meta([image(1.5)]), 1),
        "million_blobs_in_head": lambda: send(out, wire.STATUS_OK, draft_meta([]), 1_000_000),
        "three_thousand_images": lambda: send(out, wire.STATUS_OK, draft_meta([image(0)] * 3000), 3000),
        "count_differs": lambda: send(out, wire.STATUS_OK, draft_meta([image(1)]), 2, [b"x", b"y"]),
        "not_json": lambda: send(out, wire.STATUS_OK, b"\xff\xfe not json", 0),
        "deep_json": lambda: send(out, wire.STATUS_OK, b"[" * 100_000, 0),
        "bad_magic": lambda: send(out, wire.STATUS_OK, draft_meta([]), 0, magic=b"XXXX"),
        "bad_status": lambda: send(out, 9, draft_meta([]), 0),
        "huge_meta_head": lambda: child._write_all(out, wire.RESPONSE_HEAD.pack(wire.RESPONSE_MAGIC, wire.STATUS_OK, 2**31, 0)),
        "wrong_shape": lambda: send(out, wire.STATUS_OK, b'{"layout":"ko_only","layout_origin":"read","sources":"nope"}', 0),
        "surrogate_text": lambda: send(out, wire.STATUS_OK, draft_meta([]).replace(b'"sources": []', b'"sources": [{"lang": "ko", "marks": [], "text": "\\ud800"}]'), 0),
        "refusal_with_garbage": lambda: send(out, wire.STATUS_REJECTED, b'{"code":5,"what":"","limit":null,"error_class":null}', 0),
        "two_blobs_over_limit": lambda: send(out, wire.STATUS_OK, draft_meta([image(600), image(600)]), 2, [b"a" * 600, b"b" * 600]),
        "sha_lies": lambda: send(out, wire.STATUS_OK, draft_meta([image(3)]), 1, [b"abc"]),
        "bad_shape_with_big_blob_promise": lambda: (send(out, wire.STATUS_OK, draft_meta([image(150_000_000)]).replace(b'"sources": []', b'"sources": "nope"'), 1), hang()),
        "control_char_refusal": lambda: send(out, wire.STATUS_FAILED, b'{"code":"a\\nFORGED LOG LINE","what":"","limit":null,"error_class":null}', 0),
        "view_ok": lambda: send(out, wire.STATUS_OK, b'{"size": 3}', 1, [b"abc"]),
        "view_no_blob": lambda: send(out, wire.STATUS_OK, b'{"size": 3}', 0),
        "view_two_blobs": lambda: send(out, wire.STATUS_OK, b'{"size": 3}', 2, [b"abc", b"def"]),
        "view_empty": lambda: send(out, wire.STATUS_OK, b'{"size": 0}', 1),
        "view_negative": lambda: send(out, wire.STATUS_OK, b'{"size": -1}', 1),
        "view_bool": lambda: send(out, wire.STATUS_OK, b'{"size": true}', 1, [b"a"]),
        "view_extra_key": lambda: send(out, wire.STATUS_OK, b'{"size": 3, "name": "x"}', 1, [b"abc"]),
        "view_draft_instead": lambda: send(out, wire.STATUS_OK, draft_meta([]), 0),
        "view_short": lambda: (send(out, wire.STATUS_OK, b'{"size": 5}', 1, [b"abc"]), os._exit(0)),
        "view_lies_bigger": lambda: (send(out, wire.STATUS_OK, b'{"size": 2001}', 1), hang()),
        "view_long_meta": lambda: (child._write_all(out, wire.RESPONSE_HEAD.pack(wire.RESPONSE_MAGIC, wire.STATUS_OK, 5000, 1)), hang()),
        "blob_shorter_than_declared": lambda: (send(out, wire.STATUS_OK, draft_meta([image(5)]), 1, [b"abc"]), os._exit(0)),
    }
    behaviours[mode]()
    os._exit(0)
