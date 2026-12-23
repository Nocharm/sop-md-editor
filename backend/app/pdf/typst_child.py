"""Typst 조판 자식의 본체 — 임시 폴더 안의 글감들을 차례로 조판하고 끝난다. 부르는 쪽은 typst_process.run_typst 하나.

글감마다 한 줄로 답한다: 되면 DONE, 못 하면 예외 클래스 이름 — Typst 메시지에는 원문 글이 실릴 수 있어 적지 않는다. 답이 모자란 채 끝나면 그 글감에서 죽은 것이다.
윈도우 개발 PC에는 alarm도 자원 한도(resource)도 없다 — 홀로 남지 않게 하는 것만 지킨다.
"""

import os
import signal
import sys

DONE = "ok"
_MIB = 1024 * 1024


def main() -> None:
    root, font_dir, keep_output, timeout_s, memory_mib, output_mib, *names = sys.argv[2:]
    if hasattr(signal, "alarm"):
        signal.alarm(int(timeout_s))  # 기한은 부모가 지킨다 — 이것은 부모가 먼저 죽었을 때 홀로 남지 않게(기본 동작이 끝내기)
        _volunteer_for_oom_kill()
        _limit_resources(int(memory_mib), int(output_mib))
    else:
        _prepare_for_windows(int(timeout_s))
    import typst  # 한도를 건 뒤에 — 들이면서 잡는 메모리도 센다

    for name in names:
        path = os.path.join(root, name)
        try:
            # 시스템 글꼴을 보지 않아 서버 · 맥이 같은 글꼴로 찍는다(Typst에 든 DejaVu Sans Mono는 남는다 — 코드 글꼴)
            data = typst.compile(path, root=root, font_paths=[font_dir], ignore_system_fonts=True)
        except (RuntimeError, MemoryError) as exc:  # typst.TypstError도 RuntimeError — 이 글감을 못 그린다는 판정이다
            print(type(exc).__name__, flush=True)
            continue
        if keep_output == "1":
            with open(f"{path}.pdf", "wb") as output:
                output.write(data)
        print(DONE, flush=True)
    os._exit(0)  # Typst가 쥔 그림을 하나씩 놓느라 끝이 늦지 않게


def _prepare_for_windows(timeout_s: int) -> None:
    """윈도우 개발 PC — 자원 한도는 걸지 못한다. 홀로 남지 않는 것과 답의 꼴만 지킨다."""
    import faulthandler

    faulthandler.dump_traceback_later(timeout_s, exit=True)  # alarm 대신 — C 스레드가 끝내니 조판이 파이썬 잠금(GIL)을 쥐고 있어도 통한다
    sys.stdout.reconfigure(newline="\n")  # 윈도우의 print는 줄 끝을 \r\n으로 적는다 — 부모는 줄을 글자 그대로 본다


def _volunteer_for_oom_kill() -> None:
    """컨테이너 메모리가 모자라면 커널이 앱이 아니라 이 자식을 고르게 한다(리눅스)."""
    if sys.platform != "linux":
        return
    try:
        with open("/proc/self/oom_score_adj", "w", encoding="ascii") as score:
            score.write("1000")
    except OSError:  # /proc을 막은 컨테이너 — 조판은 그대로 할 수 있다
        return


def _limit_resources(memory_mib: int, output_mib: int) -> None:
    import resource

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))  # 메모리 한도에 걸리면 abort로 끝난다 — 원문이 든 덤프를 서버에 남기지 않는다
    resource.setrlimit(resource.RLIMIT_FSIZE, (output_mib * _MIB, output_mib * _MIB))
    if sys.platform == "linux":  # 맥은 RLIMIT_AS를 지키지 않는다
        resource.setrlimit(resource.RLIMIT_AS, (memory_mib * _MIB, memory_mib * _MIB))
