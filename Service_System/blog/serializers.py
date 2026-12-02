from blog.models import Comment, PracticeSession, Post
from django.utils import timezone
from rest_framework import serializers


class CurrentUserMixin:
    def current_user(self):
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        return user if user is not None and user.is_authenticated else None


class PostSerializer(CurrentUserMixin, serializers.ModelSerializer):
    author_name = serializers.CharField(source='author.username', read_only=True)
    like_count = serializers.SerializerMethodField()
    comment_count = serializers.SerializerMethodField()
    is_liked = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = Post
        # 앞의 7개는 기존 순서 유지(앱·검증 엔진 호환), 그다음은 편의 기능용, 마지막은 인터뷰핏 F1
        fields = ('id', 'author', 'title', 'text', 'created_date', 'published_date', 'image',
                  'author_name', 'view_count', 'like_count', 'comment_count', 'is_liked', 'is_mine',
                  'habit_type', 'duration_sec', 'session')
        # author는 로그인한 사용자로 서버가 지정하고, 조회수는 상세 조회로만 증가한다
        read_only_fields = ('author', 'view_count')

    def validate(self, attrs):
        """session은 요청자 본인의 연습 회차여야 하고, 검출 시각(created_date)이 그 회차 안이어야 한다.

        진행 중 회차는 항상 허용한다. 종료된 회차는 created_date가 시작~종료 사이일 때만 허용한다.
        Edge는 진행 세션을 몇 초마다 조회하고 업로드 큐로 늦게 보낼 수도 있어서,
        연습 중에 검출했지만 종료 직후에 도착한 게시물까지 거절하면 마지막 습관이 사라지기 때문이다.
        """
        session = attrs.get('session')
        if session is None or (self.instance is not None and self.instance.session_id == session.id):
            return attrs
        user = self.current_user()
        if user is None or session.author_id != user.id:
            raise serializers.ValidationError({'session': '본인의 연습 회차만 지정할 수 있습니다.'})
        if not session.is_active:
            created = attrs.get('created_date') or timezone.now()
            if not (session.started_at <= created <= session.ended_at):
                raise serializers.ValidationError({'session': '이미 종료된 연습 회차입니다.'})
        return attrs

    # 목록에서는 get_queryset의 annotate 값을 쓰고, 생성 직후처럼 없으면 직접 센다
    def get_like_count(self, post):
        count = getattr(post, 'num_likes', None)
        return post.likes.count() if count is None else count

    def get_comment_count(self, post):
        count = getattr(post, 'num_comments', None)
        return post.comments.count() if count is None else count

    def get_is_liked(self, post):
        user = self.current_user()
        return user is not None and post.likes.filter(user=user).exists()

    def get_is_mine(self, post):
        user = self.current_user()
        return user is not None and post.author_id == user.id


class PracticeSessionSerializer(serializers.ModelSerializer):
    """연습 회차. post_count는 그 회차에 올라온 습관 게시물 수"""
    is_active = serializers.BooleanField(read_only=True)
    post_count = serializers.SerializerMethodField()

    class Meta:
        model = PracticeSession
        fields = ('id', 'question', 'started_at', 'ended_at', 'is_active', 'post_count')
        read_only_fields = ('started_at', 'ended_at')

    def get_post_count(self, session):
        count = getattr(session, 'num_posts', None)
        return session.posts.count() if count is None else count


class CommentSerializer(CurrentUserMixin, serializers.ModelSerializer):
    author_name = serializers.CharField(source='author.username', read_only=True)
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = ('id', 'post', 'author', 'author_name', 'text', 'created_date', 'is_mine')
        read_only_fields = ('post', 'author', 'created_date')

    def get_is_mine(self, comment):
        user = self.current_user()
        return user is not None and comment.author_id == user.id
