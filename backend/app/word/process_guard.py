"""backend 프로세스를 같은 사용자의 다른 프로세스가 들여다보지 못하게 한다(5단계 W1b 검토) — 리눅스 `prctl(PR_SET_DUMPABLE, 0)`.

격리 자식은 남이 올린 파일을 읽는 코드라 뚫릴 수 있고, 부모와 같은 사용자라면 `/proc/<부모 pid>/environ`(시크릿)이나 메모리를 읽을 수 있다. 덤프 불가로 두면
그 파일들의 주인이 root가 되어 같은 사용자가 못 읽는다. 앱 시작 때 한 번 부른다(lifespan). 리눅스가 아니거나 실패하면 False + 로그 한 줄(앱은 계속 뜬다).
"""

import ctypes
import ctypes.util
import logging
import sys

logger = logging.getLogger(__name__)

PR_SET_DUMPABLE = 4
PR_GET_DUMPABLE = 3


def make_process_undumpable() -> bool:
    """이 프로세스를 덤프 불가로 — 성공하면 True. 리눅스 밖이면 아무것도 하지 않고 False(로그 없음)."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)
        if libc.prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) != 0:
            logger.warning("prctl(PR_SET_DUMPABLE) failed errno=%s", ctypes.get_errno())
            return False
        return libc.prctl(PR_GET_DUMPABLE, 0, 0, 0, 0) == 0
    except (OSError, AttributeError) as error:
        logger.warning("prctl(PR_SET_DUMPABLE) unavailable error_class=%s", type(error).__name__)
        return False
