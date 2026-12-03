"""인터뷰핏 F2 Edge 테스트: 진행 세션 폴링(session_poller.py)과 세션에 따른 게시 여부(changedetection.py)

실행 (Edge_System/yolov5 폴더에서): python -m unittest discover -s tests -p "test_edge_*.py" -v
"""

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest import mock

import numpy as np
import requests

from changedetection import ChangeDetection
from session_poller import SessionPoller
from test_edge_habit import FakeClock, FakePose, FakeQueue, gaze_kp, make_kp

HOST = "http://server:8000"


class FakeResponse:
    def __init__(self, status_code, body=None):
        self.status_code = status_code
        self.body = body

    def json(self):
        return self.body


class FakeHttp:
    """responses: FakeResponse / 예외 목록을 차례로 돌려준다 (다 쓰면 마지막 것 반복)"""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, headers=None, timeout=None):
        self.calls.append({"url": url, "headers": headers})
        res = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(res, Exception):
            raise res
        return res


def active(sid, question="자기소개를 해 주세요"):
    return FakeResponse(200, {"id": sid, "question": question, "is_active": True})


class SessionPollerTest(unittest.TestCase):
    def make(self, *responses, tokens=("tok",)):
        self.tokens = list(tokens)
        self.http = FakeHttp(*responses)
        return SessionPoller(HOST, lambda: self.tokens.pop(0) if self.tokens else None, session=self.http)

    def poll(self, poller):
        with redirect_stdout(io.StringIO()) as out:
            result = poller.poll_once()
        return result, out.getvalue()

    def test_active_session(self):
        poller = self.make(active(3))
        result, out = self.poll(poller)
        self.assertEqual(result, {"id": 3, "question": "자기소개를 해 주세요"})
        self.assertEqual(poller.session_id, 3)
        self.assertEqual(self.http.calls[0]["url"], HOST + "/api_root/sessions/active/")
        self.assertEqual(self.http.calls[0]["headers"]["Authorization"], "Token tok")
        self.assertIn("연습 #3 진행 중: 자기소개를 해 주세요", out)

    def test_no_session_is_204(self):
        poller = self.make(FakeResponse(204))
        result, out = self.poll(poller)
        self.assertIsNone(result)
        self.assertIsNone(poller.session_id)
        self.assertIn("대기", out)

    def test_session_end_is_detected(self):
        poller = self.make(active(3), FakeResponse(204))
        self.poll(poller)
        self.poll(poller)
        self.assertIsNone(poller.session_id)

    def test_logs_only_on_change(self):
        poller = self.make(active(3))
        self.poll(poller)
        _, out = self.poll(poller)
        self.assertEqual(out, "")

    def test_network_error_keeps_previous_state(self):
        poller = self.make(active(3), requests.ConnectionError())
        self.poll(poller)
        result, out = self.poll(poller)
        self.assertEqual(result["id"], 3)
        self.assertIn("이전 상태 유지", out)

    def test_server_error_keeps_previous_state(self):
        poller = self.make(active(3), FakeResponse(500))
        self.poll(poller)
        self.assertEqual(self.poll(poller)[0]["id"], 3)

    def test_401_refreshes_token(self):
        poller = self.make(FakeResponse(401), active(4), tokens=("old", "new"))
        self.poll(poller)
        self.assertIsNone(poller.token)
        self.poll(poller)
        self.assertEqual(self.http.calls[1]["headers"]["Authorization"], "Token new")
        self.assertEqual(poller.session_id, 4)

    def test_without_token_does_not_call_server(self):
        poller = self.make(active(3), tokens=())
        self.assertIsNone(self.poll(poller)[0])
        self.assertEqual(self.http.calls, [])

    def test_thread_polls_and_stops(self):
        poller = self.make(active(5))
        poller.interval = 0.01
        with redirect_stdout(io.StringIO()):
            poller.start()
            for _ in range(200):
                if poller.session_id == 5:
                    break
                poller._stop.wait(0.01)
            poller.stop()
        self.assertEqual(poller.session_id, 5)
        self.assertFalse(poller._thread.is_alive())


class FakePoller:
    """서버 조회 대신 테스트가 정한 회차 id를 돌려준다"""

    def __init__(self, session_id=None):
        self.session_id = session_id


class SessionGatingTest(unittest.TestCase):
    """HABIT_MODE + 진행 세션: 세션이 있을 때만 게시하고, 게시물에 세션 id를 붙인다"""

    NAMES = {0: "person", 67: "cell phone"}

    def setUp(self):
        patcher = mock.patch.dict(os.environ, {"PHOTOBLOG_USERNAME": "", "PHOTOBLOG_PASSWORD": "", "ZONE": "",
                                               "HABIT_DEBUG": "", "HABIT_MODE": "1", "STUDENT_TAG": "1234"})
        patcher.start()
        self.addCleanup(patcher.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.save_dir = Path(tmp.name)
        self.queue = FakeQueue()
        self.clock = FakeClock()
        self.pose = FakePose(make_kp())
        self.poller = FakePoller()
        with redirect_stdout(io.StringIO()):
            self.cd = ChangeDetection(self.NAMES, queue=self.queue, clock=self.clock, pose=self.pose,
                                      poller=self.poller)

    def feed(self, seconds, kp=None, step=0.2):
        self.pose.kp = make_kp() if kp is None else kp
        image = None
        with redirect_stdout(io.StringIO()) as out:
            for _ in range(round(seconds / step)):
                image = np.zeros((480, 640, 3), dtype=np.uint8)
                self.cd.add(self.NAMES, [1, 0], self.save_dir, image)
                self.clock.t = round(self.clock.t + step, 6)
        return out.getvalue(), image

    def test_no_session_means_no_post(self):
        # 앱에서 연습을 시작하지 않으면 습관이 이어져도 게시하지 않는다
        self.feed(5.0, kp=gaze_kp())
        self.feed(2.0)
        self.assertEqual(self.queue.items, [])
        self.assertEqual(self.pose.calls, 25 + 10)  # 포즈는 계속 추정 (화면 표시용)

    def test_waiting_is_shown_on_screen(self):
        _, image = self.feed(0.2)
        self.assertGreater(image.sum(), 0)

    def test_post_has_session_id(self):
        self.poller.session_id = 7
        out, _ = self.feed(5.0, kp=gaze_kp())
        self.feed(1.2)
        self.assertIn("연습 #7 시작", out)
        self.assertEqual(self.queue.items, ["[연습 #7] [시선 이탈] 5.0s · 1234"])
        self.assertEqual(self.queue.extras, [{"habit_type": "gaze_away", "duration_sec": 5.0, "session": 7}])

    def test_post_time_is_confirm_moment(self):
        self.poller.session_id = 7
        before = datetime.now()
        self.feed(5.0, kp=gaze_kp())
        self.feed(1.2)
        created = self.queue.created[0]
        self.assertGreaterEqual(created, before)
        self.assertLessEqual(created, datetime.now())

    def test_habit_before_session_start_is_not_counted(self):
        # 연습 전 2초 동안 고개를 돌리고 있다가 시작 → 시작 후 2초만 더 돌려도 확정되지 않음
        self.feed(2.0, kp=gaze_kp())
        self.poller.session_id = 7
        self.feed(2.0, kp=gaze_kp())
        self.feed(1.2)
        self.assertEqual(self.queue.items, [])

    def test_session_end_stops_posting(self):
        self.poller.session_id = 7
        self.feed(1.0)
        self.poller.session_id = None
        out, _ = self.feed(5.0, kp=gaze_kp())
        self.feed(2.0)
        self.assertIn("연습 #7 종료", out)
        self.assertEqual(self.queue.items, [])

    def test_ongoing_habit_is_posted_to_old_session_on_end(self):
        # 확정된 습관이 이어지는 중에 연습을 끝내면 그때까지의 시간으로 이전 회차에 게시
        self.poller.session_id = 7
        self.feed(4.0, kp=gaze_kp())
        self.poller.session_id = None
        self.feed(0.2, kp=gaze_kp())
        self.assertEqual(self.queue.items, ["[연습 #7] [시선 이탈] 4.0s · 1234"])
        self.assertEqual(self.queue.extras[0]["session"], 7)

    def test_new_session_resets_tracker_and_baseline(self):
        self.poller.session_id = 7
        self.feed(3.4)  # 기준값 측정 완료
        self.assertIsNotNone(self.cd.judge.calibrator.baseline)
        self.feed(2.0, kp=gaze_kp())  # 의심 2초
        self.poller.session_id = 8
        self.feed(0.2, kp=gaze_kp())
        self.assertIsNone(self.cd.judge.calibrator.baseline)  # 새 회차에서 다시 측정
        self.assertAlmostEqual(self.cd.tracker.elapsed("gaze_away"), 0.2)  # 의심 시간도 새로 셈
        self.feed(3.2, kp=gaze_kp())
        self.feed(1.2)
        self.assertEqual(self.queue.extras[-1]["session"], 8)

    def test_without_poller_habit_mode_posts_without_session(self):
        # 테스트·로컬 시험용: poller가 없으면 세션 없이 단계 5처럼 동작
        with redirect_stdout(io.StringIO()):
            cd = ChangeDetection(self.NAMES, queue=self.queue, clock=self.clock, pose=self.pose)
        self.pose.kp = gaze_kp()
        with redirect_stdout(io.StringIO()):
            for _ in range(25):
                cd.add(self.NAMES, [1, 0], self.save_dir, np.zeros((480, 640, 3), dtype=np.uint8))
                self.clock.t = round(self.clock.t + 0.2, 6)
            cd.finish_habits()
        self.assertNotIn("session", self.queue.extras[0])


if __name__ == "__main__":
    unittest.main()
