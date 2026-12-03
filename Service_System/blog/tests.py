"""blog 앱 서버 측 테스트 (Django TestCase / DRF APITestCase — 모두 unittest.TestCase 기반)

실행: python manage.py test blog -v 2
"""
import io
import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .models import PracticeSession, Post

TEMP_MEDIA_ROOT = tempfile.mkdtemp()
POSTS_URL = '/api_root/Post/'


def make_image(name='test.jpg'):
    buffer = io.BytesIO()
    Image.new('RGB', (10, 10), 'red').save(buffer, 'JPEG')
    return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/jpeg')


class TempMediaMixin:
    """업로드한 테스트 이미지가 실제 media/ 폴더에 쌓이지 않게 임시 폴더를 쓴다"""

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class PostApiTest(TempMediaMixin, APITestCase):
    def setUp(self):
        self.user = User.objects.create_user('sunwoo', password='pw-12345!')
        self.token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')
        self.post = Post.objects.create(author=self.user, title='기존 글', text='본문',
                                        published_date=timezone.now())

    def upload(self, **overrides):
        data = {'author': self.user.id, 'title': '새 글', 'text': '본문', 'image': make_image()}
        data.update(overrides)
        return self.client.post(POSTS_URL, data, format='multipart')

    def test_get_posts_with_token_returns_json_array(self):
        response = self.client.get(POSTS_URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsInstance(response.json(), list)
        self.assertEqual(len(response.json()), 1)

    def test_post_fields_keep_original_order_and_add_social_fields(self):
        post = self.client.get(POSTS_URL).json()[0]
        self.assertEqual(list(post), ['id', 'author', 'title', 'text', 'created_date', 'published_date',
                                      'image', 'author_name', 'view_count', 'like_count',
                                      'comment_count', 'is_liked', 'is_mine', 'habit_type', 'duration_sec',
                                  'session'])
        self.assertTrue(post['image'].startswith('http://testserver/media/'))

    def test_multipart_post_creates_post_with_image(self):
        response = self.upload(title='한글 제목')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Post.objects.count(), 2)
        self.assertEqual(response.json()['title'], '한글 제목')
        self.assertIn('/media/images/', response.json()['image'])

    def test_published_date_is_filled_when_not_given(self):
        before = timezone.now()
        response = self.upload()
        created = Post.objects.get(pk=response.json()['id'])
        self.assertIsNotNone(created.published_date)
        self.assertGreaterEqual(created.published_date, before)

    def test_published_date_is_kept_when_given(self):
        given = timezone.now() - timedelta(days=3)
        response = self.upload(published_date=given.isoformat())
        created = Post.objects.get(pk=response.json()['id'])
        self.assertEqual(created.published_date, given)

    def test_request_without_token_is_rejected_with_401(self):
        self.client.credentials()
        response = self.client.get(POSTS_URL)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(response['WWW-Authenticate'], 'Token')

    def test_request_with_wrong_token_is_rejected_with_401(self):
        self.client.credentials(HTTP_AUTHORIZATION='Token wrong')
        self.assertEqual(self.client.get(POSTS_URL).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_post_without_required_fields_is_rejected_with_400(self):
        response = self.client.post(POSTS_URL, {'text': '제목 없음'}, format='multipart')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('title', response.json())
        self.assertNotIn('author', response.json())  # author는 서버가 채우므로 필수 아님
        self.assertEqual(Post.objects.count(), 1)

    def test_get_single_post_by_id(self):
        response = self.client.get(f'{POSTS_URL}{self.post.pk}/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['title'], '기존 글')

    def test_delete_post_returns_204_and_removes_post(self):
        response = self.client.delete(f'{POSTS_URL}{self.post.pk}/')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Post.objects.filter(pk=self.post.pk).exists())

    def test_post_uploaded_by_api_appears_in_web_post_list(self):
        self.upload(title='API로 올린 글')
        self.assertContains(self.client.get(reverse('post_list')), 'API로 올린 글')

    def test_allow_header_contains_get_and_post(self):
        allow = self.client.get(POSTS_URL)['Allow']
        self.assertIn('GET', allow)
        self.assertIn('POST', allow)


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class HabitFieldTest(TempMediaMixin, APITestCase):
    """F1: Edge가 습관 종류(habit_type)와 지속 시간(duration_sec)을 함께 게시한다"""

    def setUp(self):
        self.user = User.objects.create_user('sunwoo', password='pw-12345!')
        self.client.force_authenticate(self.user)

    def upload(self, **extra):
        data = {'title': '[시선 이탈] 3.4s · 1234', 'text': '본문', 'image': make_image(), **extra}
        return self.client.post(POSTS_URL, data, format='multipart')

    def test_habit_post_saves_type_and_duration(self):
        response = self.upload(habit_type='gaze_away', duration_sec='3.4')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.json()['habit_type'], 'gaze_away')
        self.assertAlmostEqual(response.json()['duration_sec'], 3.4)
        post = Post.objects.get(pk=response.json()['id'])
        self.assertEqual((post.habit_type, post.duration_sec), ('gaze_away', 3.4))

    def test_fields_are_optional_for_normal_posts(self):
        # 기본 모드 게시물·앱 업로드는 기존처럼 두 필드 없이 올린다
        response = self.upload()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(response.json()['habit_type'])
        self.assertIsNone(response.json()['duration_sec'])

    def test_unknown_habit_type_is_rejected(self):
        response = self.upload(habit_type='sleeping')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('habit_type', response.json())

    def test_negative_duration_is_rejected(self):
        response = self.upload(habit_type='phone', duration_sec='-1')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('duration_sec', response.json())

    def test_list_includes_habit_fields(self):
        Post.objects.create(author=self.user, title='습관', text='t', published_date=timezone.now(),
                            habit_type='head_down', duration_sec=5.0)
        item = self.client.get(POSTS_URL).json()[0]
        self.assertEqual((item['habit_type'], item['duration_sec']), ('head_down', 5.0))


SESSIONS_URL = '/api_root/sessions/'


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class PracticeSessionApiTest(TempMediaMixin, APITestCase):
    """F2: 연습 회차 시작·종료·조회, 본인 회차만 접근, 게시물의 회차 검증, 목록 필터"""

    def setUp(self):
        self.user = User.objects.create_user('sunwoo', password='pw-12345!')
        self.other = User.objects.create_user('other', password='pw-12345!')
        self.client.force_authenticate(self.user)

    def start(self, question='자기소개를 해 주세요'):
        return self.client.post(SESSIONS_URL, {'question': question}, format='json')

    def upload(self, **extra):
        data = {'title': '[시선 이탈] 4.0s · 1234', 'text': 't', 'image': make_image(),
                'habit_type': 'gaze_away', 'duration_sec': '4.0', **extra}
        return self.client.post(POSTS_URL, data, format='multipart')

    # ------------------------------------------------------------ 시작·종료
    def test_start_session(self):
        response = self.start()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        body = response.json()
        self.assertEqual(body['question'], '자기소개를 해 주세요')
        self.assertTrue(body['is_active'])
        self.assertIsNone(body['ended_at'])
        self.assertEqual(body['post_count'], 0)
        self.assertEqual(PracticeSession.objects.get().author, self.user)

    def test_question_is_optional(self):
        self.assertEqual(self.client.post(SESSIONS_URL, {}, format='json').status_code, status.HTTP_201_CREATED)

    def test_end_session_with_patch(self):
        sid = self.start().json()['id']
        response = self.client.patch(f'{SESSIONS_URL}{sid}/', {}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.json()['is_active'])
        self.assertIsNotNone(PracticeSession.objects.get(pk=sid).ended_at)

    def test_end_with_post_for_android(self):
        sid = self.start().json()['id']
        response = self.client.post(f'{SESSIONS_URL}{sid}/end/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.json()['is_active'])
        self.assertEqual(self.client.get(f'{SESSIONS_URL}active/').status_code, status.HTTP_204_NO_CONTENT)

    def test_end_other_users_session_is_404(self):
        theirs = PracticeSession.objects.create(author=self.other)
        self.assertEqual(self.client.post(f'{SESSIONS_URL}{theirs.id}/end/').status_code, status.HTTP_404_NOT_FOUND)

    def test_ending_twice_keeps_first_end_time(self):
        sid = self.start().json()['id']
        first = self.client.patch(f'{SESSIONS_URL}{sid}/', {}, format='json').json()['ended_at']
        second = self.client.patch(f'{SESSIONS_URL}{sid}/', {}, format='json').json()['ended_at']
        self.assertEqual(first, second)

    def test_starting_new_session_ends_active_one(self):
        first = self.start().json()['id']
        second = self.start().json()['id']
        self.assertIsNotNone(PracticeSession.objects.get(pk=first).ended_at)
        self.assertIsNone(PracticeSession.objects.get(pk=second).ended_at)
        self.assertEqual(PracticeSession.objects.filter(ended_at__isnull=True).count(), 1)

    def test_starting_does_not_end_other_users_session(self):
        theirs = PracticeSession.objects.create(author=self.other)
        self.start()
        theirs.refresh_from_db()
        self.assertIsNone(theirs.ended_at)

    def test_put_and_delete_are_not_allowed(self):
        sid = self.start().json()['id']
        self.assertEqual(self.client.put(f'{SESSIONS_URL}{sid}/', {}, format='json').status_code,
                         status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(self.client.delete(f'{SESSIONS_URL}{sid}/').status_code,
                         status.HTTP_405_METHOD_NOT_ALLOWED)

    # ------------------------------------------------------------ active
    def test_active_returns_running_session(self):
        sid = self.start().json()['id']
        response = self.client.get(f'{SESSIONS_URL}active/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['id'], sid)

    def test_active_returns_204_when_none(self):
        sid = self.start().json()['id']
        self.client.patch(f'{SESSIONS_URL}{sid}/', {}, format='json')
        self.assertEqual(self.client.get(f'{SESSIONS_URL}active/').status_code, status.HTTP_204_NO_CONTENT)

    def test_active_ignores_other_users_session(self):
        PracticeSession.objects.create(author=self.other)
        self.assertEqual(self.client.get(f'{SESSIONS_URL}active/').status_code, status.HTTP_204_NO_CONTENT)

    def test_sessions_require_login(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(SESSIONS_URL).status_code, status.HTTP_401_UNAUTHORIZED)

    # ------------------------------------------------------------ 목록·접근 제한
    def test_list_is_newest_first_with_post_counts(self):
        now = timezone.now()
        old = PracticeSession.objects.create(author=self.user, started_at=now - timedelta(hours=2),
                                             ended_at=now - timedelta(hours=1))
        new = PracticeSession.objects.create(author=self.user, started_at=now - timedelta(minutes=5))
        for _ in range(2):
            Post.objects.create(author=self.user, title='t', text='t', session=new)
        PracticeSession.objects.create(author=self.other)
        body = self.client.get(SESSIONS_URL).json()
        self.assertEqual([s['id'] for s in body], [new.id, old.id])
        self.assertEqual([s['post_count'] for s in body], [2, 0])

    def test_other_users_session_is_hidden(self):
        theirs = PracticeSession.objects.create(author=self.other)
        self.assertEqual(self.client.get(f'{SESSIONS_URL}{theirs.id}/').status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.patch(f'{SESSIONS_URL}{theirs.id}/', {}, format='json').status_code,
                         status.HTTP_404_NOT_FOUND)
        theirs.refresh_from_db()
        self.assertIsNone(theirs.ended_at)

    # ------------------------------------------------------------ 게시물의 회차 검증
    def test_post_to_own_active_session(self):
        sid = self.start().json()['id']
        response = self.upload(session=sid)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.json()['session'], sid)
        self.assertEqual(self.client.get(SESSIONS_URL).json()[0]['post_count'], 1)

    def test_post_to_other_users_session_is_400(self):
        theirs = PracticeSession.objects.create(author=self.other)
        response = self.upload(session=theirs.id)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('session', response.json())

    def test_post_to_ended_session_is_400(self):
        sid = self.start().json()['id']
        self.client.patch(f'{SESSIONS_URL}{sid}/', {}, format='json')
        response = self.upload(session=sid)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('session', response.json())

    def test_late_upload_detected_during_session_is_accepted(self):
        # Edge가 연습 중에 검출했지만 종료 뒤에 도착한 게시물 (폴링 지연·업로드 큐)
        now = timezone.now()
        session = PracticeSession.objects.create(author=self.user, started_at=now - timedelta(minutes=3),
                                                 ended_at=now - timedelta(seconds=10))
        detected = (now - timedelta(seconds=30)).isoformat()
        response = self.upload(session=session.id, created_date=detected)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_upload_detected_after_session_end_is_400(self):
        now = timezone.now()
        session = PracticeSession.objects.create(author=self.user, started_at=now - timedelta(minutes=3),
                                                 ended_at=now - timedelta(seconds=10))
        response = self.upload(session=session.id, created_date=(now - timedelta(seconds=5)).isoformat())
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_nonexistent_session_is_400(self):
        self.assertEqual(self.upload(session=9999).status_code, status.HTTP_400_BAD_REQUEST)

    def test_post_without_session_still_works(self):
        response = self.upload()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(response.json()['session'])

    # ------------------------------------------------------------ 목록 필터
    def make_posts(self):
        a = PracticeSession.objects.create(author=self.user, ended_at=timezone.now())
        b = PracticeSession.objects.create(author=self.user)
        now = timezone.now()
        Post.objects.create(author=self.user, title='a-gaze', text='t', session=a, habit_type='gaze_away',
                            published_date=now)
        Post.objects.create(author=self.user, title='a-phone', text='t', session=a, habit_type='phone',
                            published_date=now)
        Post.objects.create(author=self.user, title='b-gaze', text='t', session=b, habit_type='gaze_away',
                            published_date=now)
        Post.objects.create(author=self.user, title='none', text='t', published_date=now)
        return a, b

    def titles(self, params):
        return sorted(p['title'] for p in self.client.get(POSTS_URL, params).json())

    def test_filter_by_session(self):
        a, b = self.make_posts()
        self.assertEqual(self.titles({'session': a.id}), ['a-gaze', 'a-phone'])
        self.assertEqual(self.titles({'session': b.id}), ['b-gaze'])

    def test_filter_by_habit(self):
        self.make_posts()
        self.assertEqual(self.titles({'habit': 'gaze_away'}), ['a-gaze', 'b-gaze'])

    def test_filter_by_session_and_habit(self):
        a, _ = self.make_posts()
        self.assertEqual(self.titles({'session': a.id, 'habit': 'phone'}), ['a-phone'])

    def test_filter_works_with_pagination(self):
        a, _ = self.make_posts()
        body = self.client.get(POSTS_URL, {'session': a.id, 'page': 1, 'page_size': 1}).json()
        self.assertEqual(body['count'], 2)
        self.assertEqual(len(body['results']), 1)

    def test_no_filter_returns_everything(self):
        self.make_posts()
        self.assertEqual(len(self.client.get(POSTS_URL).json()), 4)

    def test_invalid_session_filter_is_400(self):
        self.assertEqual(self.client.get(POSTS_URL, {'session': 'abc'}).status_code,
                         status.HTTP_400_BAD_REQUEST)


class SessionReportTest(APITestCase):
    """F3: 회차 리포트 집계, 직전 회차 비교, 남의 회차 차단, 추이 정렬"""

    def setUp(self):
        self.user = User.objects.create_user('sunwoo', password='pw-12345!')
        self.other = User.objects.create_user('other', password='pw-12345!')
        self.client.force_authenticate(self.user)
        self.t0 = timezone.now() - timedelta(days=1)

    def make_session(self, start_min, length_min, habits=(), user=None, ended=True):
        """t0 + start_min분에 시작해 length_min분 동안 연습한 회차와 습관 게시물들"""
        user = user or self.user
        started = self.t0 + timedelta(minutes=start_min)
        session = PracticeSession.objects.create(
            author=user, question=f'q{start_min}', started_at=started,
            ended_at=started + timedelta(minutes=length_min) if ended else None)
        for habit in habits:
            Post.objects.create(author=user, title=habit, text='t', habit_type=habit, duration_sec=4.0,
                                session=session, created_date=started)
        return session

    def report(self, session):
        return self.client.get(f'{SESSIONS_URL}{session.id}/report/')

    # ------------------------------------------------------------ 리포트 집계
    def test_report_counts_each_habit(self):
        s = self.make_session(0, 2, ['gaze_away', 'gaze_away', 'face_touch'])
        body = self.report(s).json()
        self.assertEqual(body['session']['id'], s.id)
        self.assertEqual(body['counts'], {'gaze_away': 2, 'head_down': 0, 'face_touch': 1, 'phone': 0})
        self.assertEqual(body['total'], 3)
        self.assertEqual(body['minutes'], 2.0)
        self.assertEqual(body['per_minute'], 1.5)

    def test_posts_without_habit_are_not_counted(self):
        s = self.make_session(0, 1, ['phone'])
        Post.objects.create(author=self.user, title='upload', text='t', session=s)
        self.assertEqual(self.report(s).json()['total'], 1)

    def test_first_session_has_no_comparison(self):
        body = self.report(self.make_session(0, 2, ['phone'])).json()
        self.assertIsNone(body['previous'])
        self.assertIsNone(body['change'])

    def test_empty_session_has_zero_per_minute(self):
        body = self.report(self.make_session(0, 3)).json()
        self.assertEqual(body['total'], 0)
        self.assertEqual(body['per_minute'], 0.0)

    def test_active_session_uses_time_so_far(self):
        s = PracticeSession.objects.create(author=self.user, started_at=timezone.now() - timedelta(minutes=2))
        body = self.report(s).json()
        self.assertTrue(body['session']['is_active'])
        self.assertAlmostEqual(body['minutes'], 2.0, delta=0.1)

    # ------------------------------------------------------------ 직전 회차 비교
    def test_compares_with_previous_session(self):
        self.make_session(0, 2, ['gaze_away'] * 3 + ['face_touch'])   # 4회 / 2분 = 2.0
        s = self.make_session(10, 2, ['gaze_away', 'phone'])          # 2회 / 2분 = 1.0
        body = self.report(s).json()
        self.assertEqual(body['previous']['total'], 4)
        self.assertEqual(body['previous']['per_minute'], 2.0)
        self.assertEqual(body['change']['total'], -50.0)
        self.assertEqual(body['change']['per_minute'], -50.0)
        self.assertEqual(body['change']['counts'], {'gaze_away': -2, 'head_down': 0, 'face_touch': -1, 'phone': 1})

    def test_previous_is_the_session_right_before(self):
        first = self.make_session(0, 1, ['phone'])
        second = self.make_session(10, 1, ['phone', 'phone'])
        self.make_session(20, 1)
        self.assertEqual(self.report(second).json()['previous']['id'], first.id)

    def test_change_rate_is_null_when_previous_had_no_habits(self):
        self.make_session(0, 2)
        body = self.report(self.make_session(10, 2, ['phone'])).json()
        self.assertEqual(body['previous']['total'], 0)
        self.assertIsNone(body['change']['total'])
        self.assertIsNone(body['change']['per_minute'])
        self.assertEqual(body['change']['counts']['phone'], 1)

    def test_other_users_session_is_not_previous(self):
        self.make_session(0, 1, ['phone'], user=self.other)
        self.assertIsNone(self.report(self.make_session(10, 1)).json()['previous'])

    # ------------------------------------------------------------ 권한
    def test_other_users_report_is_404(self):
        s = self.make_session(0, 1, user=self.other)
        self.assertEqual(self.report(s).status_code, status.HTTP_404_NOT_FOUND)

    def test_report_requires_login(self):
        s = self.make_session(0, 1)
        self.client.force_authenticate(None)
        self.assertEqual(self.report(s).status_code, status.HTTP_401_UNAUTHORIZED)

    # ------------------------------------------------------------ 추이
    def trend(self, query=''):
        return self.client.get(f'{SESSIONS_URL}trend/{query}')

    def test_trend_is_oldest_first_with_round_numbers(self):
        a = self.make_session(0, 2, ['phone'] * 4)
        b = self.make_session(10, 2, ['phone'] * 2)
        c = self.make_session(20, 2, ['phone'])
        body = self.trend().json()
        self.assertEqual([r['id'] for r in body], [a.id, b.id, c.id])
        self.assertEqual([r['round'] for r in body], [1, 2, 3])
        self.assertEqual([r['per_minute'] for r in body], [2.0, 1.0, 0.5])
        self.assertEqual(body[0]['total'], 4)
        self.assertEqual(body[0]['minutes'], 2.0)

    def test_trend_limit_keeps_latest(self):
        sessions = [self.make_session(i * 10, 1) for i in range(5)]
        body = self.trend('?limit=2').json()
        self.assertEqual([r['id'] for r in body], [sessions[3].id, sessions[4].id])
        self.assertEqual([r['round'] for r in body], [4, 5])

    def test_trend_skips_active_and_other_users(self):
        done = self.make_session(0, 1)
        self.make_session(5, 1, user=self.other)
        self.make_session(10, 0, ended=False)
        self.assertEqual([r['id'] for r in self.trend().json()], [done.id])

    def test_trend_counts_only_habit_posts(self):
        s = self.make_session(0, 1, ['phone'])
        Post.objects.create(author=self.user, title='upload', text='t', session=s)
        self.assertEqual(self.trend().json()[0]['total'], 1)

    def test_trend_invalid_limit_is_400(self):
        for query in ('?limit=0', '?limit=abc', '?limit=51'):
            self.assertEqual(self.trend(query).status_code, status.HTTP_400_BAD_REQUEST, query)

    def test_trend_is_not_treated_as_session_id(self):
        self.assertEqual(self.trend().status_code, status.HTTP_200_OK)
        self.assertEqual(self.trend().json(), [])


class OptionalPaginationTest(APITestCase):
    """?page= 가 없으면 기존처럼 배열, 있으면 페이지네이션 응답"""

    def setUp(self):
        self.user = User.objects.create_user('sunwoo', password='pw-12345!')
        self.client.force_authenticate(self.user)
        now = timezone.now()
        # 0번이 가장 오래된 글, 24번이 가장 최신 글 (목록은 최신순)
        for i in range(25):
            Post.objects.create(author=self.user, title=f'글 {i}', text='본문',
                                published_date=now - timedelta(minutes=25 - i))

    def test_without_page_returns_full_array(self):
        response = self.client.get(POSTS_URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsInstance(response.json(), list)
        self.assertEqual(len(response.json()), 25)

    def test_page_param_returns_paginated_object(self):
        response = self.client.get(POSTS_URL, {'page': 1})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        body = response.json()
        self.assertEqual(body['count'], 25)
        self.assertEqual(len(body['results']), 10)
        self.assertEqual(body['results'][0]['title'], '글 24')
        self.assertIsNone(body['previous'])
        self.assertIn('page=2', body['next'])

    def test_last_page_has_remaining_items(self):
        body = self.client.get(POSTS_URL, {'page': 3}).json()
        self.assertEqual(len(body['results']), 5)
        self.assertEqual(body['results'][-1]['title'], '글 0')
        self.assertIsNone(body['next'])

    def test_page_size_param_changes_page_length(self):
        body = self.client.get(POSTS_URL, {'page': 1, 'page_size': 4}).json()
        self.assertEqual(len(body['results']), 4)

    def test_page_size_is_capped(self):
        body = self.client.get(POSTS_URL, {'page': 1, 'page_size': 1000}).json()
        self.assertEqual(len(body['results']), 25)  # 최대 100개까지라 25개 전부

    def test_page_out_of_range_returns_404(self):
        response = self.client.get(POSTS_URL, {'page': 99})
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_page_size_without_page_still_returns_array(self):
        response = self.client.get(POSTS_URL, {'page_size': 4})
        self.assertIsInstance(response.json(), list)
        self.assertEqual(len(response.json()), 25)


class TokenAuthTest(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user('sunwoo', password='pw-12345!')

    def test_token_is_issued_with_correct_password(self):
        response = self.client.post('/api-token-auth/', {'username': 'sunwoo', 'password': 'pw-12345!'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['token'], Token.objects.get(user=self.user).key)

    def test_token_is_not_issued_with_wrong_password(self):
        response = self.client.post('/api-token-auth/', {'username': 'sunwoo', 'password': 'wrong'})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Token.objects.exists())

    def test_issued_token_can_read_post_list(self):
        token = self.client.post('/api-token-auth/', {'username': 'sunwoo', 'password': 'pw-12345!'}).json()['token']
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        self.assertEqual(self.client.get(POSTS_URL).status_code, status.HTTP_200_OK)

    def test_login_response_includes_user_id_and_username(self):
        response = self.client.post('/api-token-auth/', {'username': 'sunwoo', 'password': 'pw-12345!'})
        self.assertEqual(response.json()['user_id'], self.user.id)
        self.assertEqual(response.json()['username'], 'sunwoo')


# ---------------------------------------------------------------- Task 8: 편의 기능 (로그인·삭제·조회수·좋아요·댓글)

class SocialApiTestCase(TempMediaMixin, APITestCase):
    """작성자(sunwoo)와 다른 사용자(friend) 두 계정으로 테스트한다"""

    def setUp(self):
        self.owner = User.objects.create_user('sunwoo', password='pw-12345!')
        self.friend = User.objects.create_user('friend', password='pw-12345!')
        self.post = Post.objects.create(author=self.owner, title='내 글', text='본문',
                                        published_date=timezone.now())
        self.login_as(self.owner)

    def login_as(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def detail_url(self, post=None):
        return f'{POSTS_URL}{(post or self.post).pk}/'


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class LoginAuthorTest(SocialApiTestCase):
    """기능 1. 로그인 — 업로드한 사용자가 author로 자동 지정된다"""

    def test_author_is_set_to_logged_in_user(self):
        self.login_as(self.friend)
        response = self.client.post(POSTS_URL, {'title': 't', 'text': 't', 'image': make_image()},
                                    format='multipart')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.json()['author'], self.friend.id)
        self.assertEqual(response.json()['author_name'], 'friend')

    def test_author_sent_by_client_is_ignored(self):
        self.login_as(self.friend)
        response = self.client.post(POSTS_URL, {'author': self.owner.id, 'title': 't', 'text': 't',
                                                'image': make_image()}, format='multipart')
        self.assertEqual(Post.objects.get(pk=response.json()['id']).author, self.friend)

    def test_is_mine_depends_on_logged_in_user(self):
        self.assertTrue(self.client.get(self.detail_url()).json()['is_mine'])
        self.login_as(self.friend)
        self.assertFalse(self.client.get(self.detail_url()).json()['is_mine'])

    def test_post_list_is_ordered_newest_first(self):
        Post.objects.create(author=self.owner, title='옛날 글', text='t',
                            published_date=timezone.now() - timedelta(days=1))
        Post.objects.create(author=self.owner, title='새 글', text='t',
                            published_date=timezone.now() + timedelta(seconds=1))
        titles = [post['title'] for post in self.client.get(POSTS_URL).json()]
        self.assertEqual(titles, ['새 글', '내 글', '옛날 글'])


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class DeletePermissionTest(SocialApiTestCase):
    """기능 5. 삭제 — 작성자만 수정·삭제할 수 있다"""

    def test_author_can_delete_own_post(self):
        self.assertEqual(self.client.delete(self.detail_url()).status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Post.objects.filter(pk=self.post.pk).exists())

    def test_other_user_cannot_delete_post(self):
        self.login_as(self.friend)
        response = self.client.delete(self.detail_url())
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(Post.objects.filter(pk=self.post.pk).exists())

    def test_other_user_cannot_edit_post(self):
        self.login_as(self.friend)
        response = self.client.patch(self.detail_url(), {'title': '바꿈'})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, '내 글')

    def test_other_user_can_still_read_post(self):
        self.login_as(self.friend)
        self.assertEqual(self.client.get(self.detail_url()).status_code, status.HTTP_200_OK)


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class ViewCountTest(SocialApiTestCase):
    """기능 4. 조회수 — 상세 조회할 때마다 1 증가"""

    def test_new_post_has_zero_views(self):
        self.assertEqual(self.client.get(POSTS_URL).json()[0]['view_count'], 0)

    def test_detail_view_increments_view_count(self):
        self.assertEqual(self.client.get(self.detail_url()).json()['view_count'], 1)
        self.assertEqual(self.client.get(self.detail_url()).json()['view_count'], 2)
        self.post.refresh_from_db()
        self.assertEqual(self.post.view_count, 2)

    def test_list_does_not_increment_view_count(self):
        self.client.get(POSTS_URL)
        self.post.refresh_from_db()
        self.assertEqual(self.post.view_count, 0)

    def test_view_count_cannot_be_changed_by_client(self):
        self.client.patch(self.detail_url(), {'view_count': 999})
        self.post.refresh_from_db()
        self.assertEqual(self.post.view_count, 0)

    def test_detail_of_missing_post_returns_404(self):
        self.assertEqual(self.client.get(f'{POSTS_URL}999/').status_code, status.HTTP_404_NOT_FOUND)


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class LikeTest(SocialApiTestCase):
    """기능 2. 좋아요 — POST로 좋아요, DELETE로 취소. 사용자당 1회"""

    def like_url(self):
        return f'{self.detail_url()}like/'

    def test_like_post(self):
        self.login_as(self.friend)
        response = self.client.post(self.like_url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), {'is_liked': True, 'like_count': 1})

    def test_like_twice_counts_once(self):
        self.client.post(self.like_url())
        self.assertEqual(self.client.post(self.like_url()).json()['like_count'], 1)
        self.assertEqual(self.post.likes.count(), 1)

    def test_unlike_post(self):
        self.client.post(self.like_url())
        response = self.client.delete(self.like_url())
        self.assertEqual(response.json(), {'is_liked': False, 'like_count': 0})

    def test_unlike_without_like_is_harmless(self):
        self.assertEqual(self.client.delete(self.like_url()).json()['like_count'], 0)

    def test_like_count_and_is_liked_are_per_user(self):
        self.client.post(self.like_url())
        self.login_as(self.friend)
        post = self.client.get(POSTS_URL).json()[0]
        self.assertEqual(post['like_count'], 1)
        self.assertFalse(post['is_liked'])
        self.client.post(self.like_url())
        post = self.client.get(POSTS_URL).json()[0]
        self.assertEqual((post['like_count'], post['is_liked']), (2, True))

    def test_like_requires_login(self):
        self.client.credentials()
        self.assertEqual(self.client.post(self.like_url()).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_like_missing_post_returns_404(self):
        self.assertEqual(self.client.post(f'{POSTS_URL}999/like/').status_code, status.HTTP_404_NOT_FOUND)

    def test_like_str_shows_user_and_post(self):
        self.client.post(self.like_url())
        self.assertEqual(str(self.post.likes.get()), 'sunwoo ♥ 내 글')

    def test_likes_are_deleted_with_post(self):
        self.client.post(self.like_url())
        self.client.delete(self.detail_url())
        self.assertEqual(User.objects.get(pk=self.owner.pk).likes.count(), 0)


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class CommentTest(SocialApiTestCase):
    """기능 3. 댓글 — 게시물별 목록·작성, 작성자만 삭제"""

    def comments_url(self):
        return f'{self.detail_url()}comments/'

    def write(self, text='좋은 사진이네요'):
        return self.client.post(self.comments_url(), {'text': text})

    def test_comment_list_is_empty_at_first(self):
        response = self.client.get(self.comments_url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), [])

    def test_write_comment(self):
        self.login_as(self.friend)
        response = self.write('멋져요!')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        comment = response.json()
        self.assertEqual(comment['text'], '멋져요!')
        self.assertEqual(comment['author_name'], 'friend')
        self.assertTrue(comment['is_mine'])
        self.assertEqual(list(comment), ['id', 'post', 'author', 'author_name', 'text',
                                         'created_date', 'is_mine'])

    def test_comments_are_listed_oldest_first(self):
        self.write('첫 댓글')
        self.login_as(self.friend)
        self.write('두 번째 댓글')
        comments = self.client.get(self.comments_url()).json()
        self.assertEqual([c['text'] for c in comments], ['첫 댓글', '두 번째 댓글'])
        self.assertEqual([c['is_mine'] for c in comments], [False, True])

    def test_empty_comment_is_rejected(self):
        self.assertEqual(self.write('   ').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.post.comments.count(), 0)

    def test_comment_count_is_shown_in_post(self):
        self.write()
        self.write()
        self.assertEqual(self.client.get(POSTS_URL).json()[0]['comment_count'], 2)

    def test_author_can_delete_own_comment(self):
        comment_id = self.write().json()['id']
        response = self.client.delete(f'/api_root/Comment/{comment_id}/')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(self.post.comments.count(), 0)

    def test_other_user_cannot_delete_comment(self):
        comment_id = self.write().json()['id']
        self.login_as(self.friend)
        response = self.client.delete(f'/api_root/Comment/{comment_id}/')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.post.comments.count(), 1)

    def test_friend_can_comment_on_others_post(self):
        self.login_as(self.friend)
        self.assertEqual(self.write().status_code, status.HTTP_201_CREATED)

    def test_comments_require_login(self):
        self.client.credentials()
        self.assertEqual(self.client.get(self.comments_url()).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_comments_are_deleted_with_post(self):
        self.write()
        self.client.delete(self.detail_url())
        self.assertEqual(User.objects.get(pk=self.owner.pk).comments.count(), 0)

    def test_comment_str_shows_author_and_text(self):
        comment_id = self.write('짧은 댓글').json()['id']
        comment = self.post.comments.get(pk=comment_id)
        self.assertEqual(str(comment), 'sunwoo: 짧은 댓글')


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class WebViewTest(TempMediaMixin, TestCase):
    def setUp(self):
        self.user = User.objects.create_user('sunwoo', password='pw-12345!')

    def login(self):
        self.client.login(username='sunwoo', password='pw-12345!')

    def test_blog_title_is_interviewfit(self):
        response = self.client.get(reverse('post_list'))
        self.assertContains(response, '<title>InterviewFit</title>', html=False)
        self.assertNotContains(response, 'Intruder Detection')

    def test_post_list_shows_only_published_posts(self):
        Post.objects.create(author=self.user, title='공개 글', text='t', published_date=timezone.now())
        Post.objects.create(author=self.user, title='임시 글', text='t')
        Post.objects.create(author=self.user, title='예약 글', text='t',
                            published_date=timezone.now() + timedelta(days=1))
        response = self.client.get(reverse('post_list'))
        self.assertContains(response, '공개 글')
        self.assertNotContains(response, '임시 글')
        self.assertNotContains(response, '예약 글')

    def test_post_detail_shows_title_and_image(self):
        post = Post.objects.create(author=self.user, title='상세 글', text='t', image=make_image())
        response = self.client.get(reverse('post_detail', args=[post.pk]))
        self.assertContains(response, '상세 글')
        self.assertContains(response, post.image.url)

    def test_post_detail_of_missing_post_returns_404(self):
        self.assertEqual(self.client.get(reverse('post_detail', args=[999])).status_code, 404)

    def test_anonymous_user_is_redirected_to_login_for_new_and_edit(self):
        post = Post.objects.create(author=self.user, title='t', text='t')
        for url in [reverse('post_new'), reverse('post_edit', args=[post.pk])]:
            response = self.client.get(url)
            self.assertRedirects(response, f'/api-auth/login/?next={url}', fetch_redirect_response=False)

    def test_new_post_form_is_shown_with_image_field(self):
        self.login()
        response = self.client.get(reverse('post_new'))
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, 'name="image"')

    def test_new_post_with_image_is_saved_and_published(self):
        self.login()
        response = self.client.post(reverse('post_new'), {'title': '웹 글', 'text': 't', 'image': make_image()})
        post = Post.objects.get(title='웹 글')
        self.assertRedirects(response, reverse('post_detail', args=[post.pk]))
        self.assertEqual(post.author, self.user)
        self.assertIsNotNone(post.published_date)
        self.assertTrue(post.image.name.startswith('images/'))

    def test_new_post_without_image_uses_default_image(self):
        self.login()
        self.client.post(reverse('post_new'), {'title': '이미지 없음', 'text': 't'})
        self.assertEqual(Post.objects.get(title='이미지 없음').image.name, 'images/default_error.png')

    def test_new_post_without_title_is_not_saved(self):
        self.login()
        response = self.client.post(reverse('post_new'), {'title': '', 'text': 't'})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Post.objects.exists())

    def test_edit_form_is_prefilled(self):
        self.login()
        post = Post.objects.create(author=self.user, title='원래 제목', text='t')
        self.assertContains(self.client.get(reverse('post_edit', args=[post.pk])), '원래 제목')

    def test_edit_without_new_image_keeps_existing_image(self):
        self.login()
        post = Post.objects.create(author=self.user, title='원래 제목', text='t', image=make_image())
        old_image = post.image.name
        self.client.post(reverse('post_edit', args=[post.pk]), {'title': '바뀐 제목', 'text': 't'})
        post.refresh_from_db()
        self.assertEqual(post.title, '바뀐 제목')
        self.assertEqual(post.image.name, old_image)

    def test_js_test_page_is_rendered(self):
        self.assertContains(self.client.get(reverse('js_test')), 'Number guessing game')


class PostModelTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('sunwoo', password='pw-12345!')
        self.post = Post.objects.create(author=self.user, title='모델 글', text='t')

    def test_str_returns_title(self):
        self.assertEqual(str(self.post), '모델 글')

    def test_publish_sets_published_date(self):
        self.assertIsNone(self.post.published_date)
        self.post.publish()
        self.post.refresh_from_db()
        self.assertIsNotNone(self.post.published_date)

    def test_default_image_is_default_error_png(self):
        self.assertEqual(self.post.image.name, 'images/default_error.png')
