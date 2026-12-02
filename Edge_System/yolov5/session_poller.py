"""
인터뷰핏 F2: 진행 중인 연습 회차(세션)를 서버에서 주기적으로 조회한다.

앱에서 "연습 시작"을 누르면 서버에 진행 중 회차가 생기고, Edge는 SESSION_POLL_SEC초마다
GET /api_root/sessions/active/ 로 그 회차를 알아낸다 (200: 진행 중 회차, 204: 없음).
Edge는 진행 중 회차가 있을 때만 습관을 판정·게시하고, 게시물에 그 회차 id를 붙인다.
Edge 계정(PHOTOBLOG_USERNAME)과 앱 로그인 계정이 같아야 같은 회차를 본다.

조회는 백그라운드 스레드가 맡아 검출 루프가 네트워크를 기다리지 않는다.
네트워크 오류 때는 직전 상태를 유지한다 (잠깐 끊겨도 연습이 끊기지 않게).
"""

import threading
from datetime import datetime

import requests

ACTIVE_PATH = "/api_root/sessions/active/"


def log(msg):
    print(f"[Session {datetime.now():%H:%M:%S}] {msg}", flush=True)


class SessionPoller:
    def __init__(self, host, token_provider, session=None, interval=5.0, timeout=5):
        self.host = host.rstrip("/")
        self.token_provider = token_provider
        self.http = session or requests.Session()
        self.interval = interval
        self.timeout = timeout
        self.token = None
        self.active = None  # 진행 중 회차 {"id": 3, "question": "..."} 또는 None
        self.polled = False  # 한 번이라도 조회에 성공했는지
        self._stop = threading.Event()
        self._thread = None

    @property
    def session_id(self):
        active = self.active
        return None if active is None else active["id"]

    def poll_once(self):
        """서버에 한 번 물어보고 self.active를 갱신한다. 갱신된 값을 돌려준다"""
        if self.token is None:
            self.token = self.token_provider()
            if self.token is None:
                return self.active
        try:
            res = self.http.get(
                self.host + ACTIVE_PATH,
                headers={"Authorization": "Token " + self.token, "Accept": "application/json"},
                timeout=self.timeout,
            )
        except requests.RequestException as e:
            log(f"조회 실패 ({type(e).__name__}) → 이전 상태 유지")
            return self.active
        if res.status_code == 401:
            self.token = None  # 다음 조회 때 토큰을 다시 받는다
            return self.active
        if res.status_code == 204:
            new = None
        elif res.status_code == 200:
            body = res.json()
            new = {"id": body["id"], "question": body.get("question", "")}
        else:
            log(f"조회 실패 HTTP {res.status_code} → 이전 상태 유지")
            return self.active
        self._report_change(new)
        self.active = new
        self.polled = True
        return new

    def _report_change(self, new):
        old_id = self.session_id
        new_id = None if new is None else new["id"]
        if new_id == old_id and self.polled:
            return
        if new_id is None:
            log("진행 중인 연습이 없습니다 → 대기 (앱에서 '연습 시작'을 누르세요)")
        else:
            log(f"연습 #{new_id} 진행 중: {new['question'] or '(질문 없음)'}")

    # ------------------------------------------------------------ 스레드

    def start(self):
        self._thread = threading.Thread(target=self._run, name="SessionPoller", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=self.timeout + 1)

    def _run(self):
        while not self._stop.is_set():
            self.poll_once()
            self._stop.wait(self.interval)
