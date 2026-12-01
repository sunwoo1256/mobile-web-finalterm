"""측정 보조 스크립트(tools/count_posts.py)의 집계 함수 테스트

실행 (Edge_System/yolov5 폴더에서): python -m unittest discover -s tests -p "test_edge_*.py" -v
"""

import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from count_posts import count_posts, local_naive, parse_time  # noqa: E402


def iso(dt):
    """로컬 시각을 서버 응답처럼 시간대가 붙은 ISO 문자열로"""
    return dt.astimezone().isoformat()


class CountPostsTest(unittest.TestCase):
    T0 = datetime(2026, 12, 2, 2, 10, 0)

    def post(self, sec, title="person", habit=None):
        return {"created_date": iso(self.T0 + timedelta(seconds=sec)), "title": title, "habit_type": habit}

    def test_counts_only_inside_range(self):
        posts = [self.post(-1), self.post(0), self.post(30), self.post(75), self.post(76)]
        picked, _ = count_posts(posts, self.T0, self.T0 + timedelta(seconds=75))
        self.assertEqual(len(picked), 3)  # 시작·종료 시각 포함

    def test_groups_by_habit_type(self):
        posts = [self.post(1), self.post(2, habit="gaze_away"), self.post(3, habit="gaze_away")]
        _, by_type = count_posts(posts, self.T0, self.T0 + timedelta(seconds=10))
        self.assertEqual(by_type, {"(기본 모드)": 1, "gaze_away": 2})

    def test_tag_filter(self):
        posts = [self.post(1, "[시선 이탈] 3.0s · 1234"), self.post(2, "person")]
        picked, _ = count_posts(posts, self.T0, self.T0 + timedelta(seconds=10), tag="1234")
        self.assertEqual([p["title"] for p in picked], ["[시선 이탈] 3.0s · 1234"])

    def test_parse_time(self):
        self.assertEqual(parse_time("02:10:00", today=date(2026, 12, 2)), self.T0)
        self.assertEqual(parse_time("2026-12-02 02:10:00"), self.T0)

    def test_local_naive_converts_server_timezone(self):
        utc = (self.T0.astimezone(timezone.utc)).isoformat().replace("+00:00", "Z")
        self.assertEqual(local_naive(utc), self.T0)


if __name__ == "__main__":
    unittest.main()
