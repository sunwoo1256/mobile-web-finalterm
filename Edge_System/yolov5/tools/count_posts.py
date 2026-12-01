"""
측정 보조: 시작~종료 시각 사이에 생성된 게시물 수를 서버 API로 세어 출력한다.
(보고서의 "적용 전 / 적용 후" 게시물 수 측정용)

사용 (Edge_System/yolov5 폴더에서)
  python tools/count_posts.py --start 02:10:00 --end 02:11:15
  python tools/count_posts.py --start "2026-12-02 02:10:00" --end "2026-12-02 02:11:15" --tag 1234

  --start / --end  시각 (HH:MM:SS면 오늘 날짜). 서버의 created_date(= Edge가 검출한 시각)로 비교한다
  --tag            제목에 이 문자열이 들어간 게시물만 센다 (예: STUDENT_TAG)

환경변수 (detect.py와 같음): PHOTOBLOG_HOST, PHOTOBLOG_USERNAME, PHOTOBLOG_PASSWORD
"""

import argparse
import os
import sys
from collections import Counter
from datetime import date, datetime

import requests


def parse_time(text, today=None):
    """'HH:MM:SS'(오늘) 또는 'YYYY-MM-DD HH:MM:SS' → 시간대 없는 로컬 datetime"""
    text = text.strip()
    if len(text) <= 8:
        t = datetime.strptime(text, "%H:%M:%S").time()
        return datetime.combine(today or date.today(), t)
    return datetime.fromisoformat(text)


def local_naive(iso_text):
    """서버가 준 ISO 시각(+09:00 등)을 이 PC의 로컬 시각(시간대 없음)으로 바꾼다"""
    dt = datetime.fromisoformat(iso_text.replace("Z", "+00:00"))
    return dt.astimezone().replace(tzinfo=None) if dt.tzinfo else dt


def count_posts(posts, start, end, tag=""):
    """start <= created_date <= end 이고 제목에 tag가 들어간 게시물. (목록, 습관 종류별 개수)"""
    picked = [
        p for p in posts if start <= local_naive(p["created_date"]) <= end and tag in p.get("title", "")
    ]
    by_type = Counter(p.get("habit_type") or "(기본 모드)" for p in picked)
    return picked, by_type


def main():
    parser = argparse.ArgumentParser(description="시각 범위 안의 게시물 수를 센다")
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--tag", default="")
    args = parser.parse_args()

    host = os.environ.get("PHOTOBLOG_HOST", "http://127.0.0.1:8000").rstrip("/")
    username = os.environ.get("PHOTOBLOG_USERNAME", "")
    password = os.environ.get("PHOTOBLOG_PASSWORD", "")
    if not username or not password:
        sys.exit("PHOTOBLOG_USERNAME / PHOTOBLOG_PASSWORD 환경변수가 필요합니다")

    res = requests.post(host + "/api-token-auth/", data={"username": username, "password": password}, timeout=10)
    res.raise_for_status()
    headers = {"Authorization": "Token " + res.json()["token"]}
    posts = requests.get(host + "/api_root/Post/", headers=headers, timeout=30).json()

    start, end = parse_time(args.start), parse_time(args.end)
    picked, by_type = count_posts(posts, start, end, args.tag)
    print(f"서버: {host}  계정: {username}")
    print(f"범위: {start:%Y-%m-%d %H:%M:%S} ~ {end:%H:%M:%S} ({(end - start).total_seconds():.0f}초)"
          + (f"  제목 포함: {args.tag}" if args.tag else ""))
    print(f"게시물 수: {len(picked)}")
    for kind, n in sorted(by_type.items()):
        print(f"  {kind}: {n}")
    for p in sorted(picked, key=lambda p: p["created_date"]):
        print(f"  - {local_naive(p['created_date']):%H:%M:%S}  {p['title']}")


if __name__ == "__main__":
    main()
