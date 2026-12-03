"""인터뷰핏 F3: 연습 회차 리포트와 회차별 추이 계산.

뷰(views.SessionViewSet.report / trend)는 이 모듈의 결과를 그대로 JSON으로 돌려준다.
'습관 횟수'는 그 회차에 올라온 습관 게시물(habit_type이 있는 Post) 수다.
"""
from django.db.models import Count, Q
from django.utils import timezone

from .models import PracticeSession, Post

HABITS = [code for code, _ in Post.HABIT_CHOICES]


def session_minutes(session, now=None):
    """연습 시간(분). 진행 중이면 지금까지"""
    end = session.ended_at or now or timezone.now()
    return max(0.0, (end - session.started_at).total_seconds() / 60)


def per_minute(total, minutes):
    """분당 습관 횟수. 연습 시간이 0이면 계산할 수 없으므로 None"""
    return round(total / minutes, 2) if minutes > 0 else None


def change_rate(current, previous):
    """직전 대비 증감률(%). 직전 값이 없거나 0이면 비율을 낼 수 없으므로 None. 예: 2 → 1 이면 -50.0"""
    if current is None or not previous:
        return None
    return round((current - previous) / previous * 100, 1)


def habit_counts(session):
    """습관별 횟수. 4가지 습관이 항상 모두 들어 있다 (없으면 0)"""
    rows = (session.posts.filter(habit_type__in=HABITS)
            .values('habit_type').annotate(n=Count('id')))
    counts = dict.fromkeys(HABITS, 0)
    counts.update({row['habit_type']: row['n'] for row in rows})
    return counts


def session_summary(session, now=None):
    """회차 하나의 집계: 습관별 횟수, 총 횟수, 연습 시간(분), 분당 습관 횟수"""
    counts = habit_counts(session)
    total = sum(counts.values())
    minutes = session_minutes(session, now)
    return {
        'id': session.id,
        'counts': counts,
        'total': total,
        'minutes': round(minutes, 2),
        'per_minute': per_minute(total, minutes),
    }


def previous_session(session):
    """같은 사용자의 바로 앞 회차 (시작 시각 기준). 없으면 None"""
    return (PracticeSession.objects.filter(author=session.author)
            .filter(Q(started_at__lt=session.started_at) | Q(started_at=session.started_at, id__lt=session.id))
            .order_by('-started_at', '-id').first())


def build_report(session, now=None):
    """GET /sessions/{id}/report/ 응답 본문 (session 필드는 뷰가 채운다)"""
    current = session_summary(session, now)
    prev = previous_session(session)
    report = {**current, 'previous': None, 'change': None}
    if prev is not None:
        before = session_summary(prev, now)
        report['previous'] = before
        report['change'] = {
            'total': change_rate(current['total'], before['total']),
            'per_minute': change_rate(current['per_minute'], before['per_minute']),
            # 습관별로는 횟수 차이 (+1, -2). 횟수가 작아 비율은 의미가 적다
            'counts': {h: current['counts'][h] - before['counts'][h] for h in HABITS},
        }
    return report


def build_trend(user, limit, now=None):
    """GET /sessions/trend/ 응답: 끝난 회차 중 최근 limit개를 오래된 것부터.

    round는 그 사용자의 몇 번째 연습인지 (1부터). 진행 중인 회차는 값이 계속 변하므로 넣지 않는다.
    """
    sessions = (PracticeSession.objects.filter(author=user)
                .annotate(habit_total=Count('posts', filter=Q(posts__habit_type__in=HABITS)))
                .order_by('started_at', 'id'))
    rows = []
    for number, s in enumerate(sessions, start=1):
        if s.ended_at is None:
            continue
        minutes = session_minutes(s, now)
        rows.append({
            'id': s.id,
            'round': number,
            'started_at': s.started_at,
            'question': s.question,
            'total': s.habit_total,
            'minutes': round(minutes, 2),
            'per_minute': per_minute(s.habit_total, minutes),
        })
    return rows[-limit:]
