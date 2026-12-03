from django.contrib.auth.decorators import login_required
from django.db.models import Count, F
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from .models import Comment, Like, PracticeSession, Post
from .forms import PostForm
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.decorators import action
from rest_framework.response import Response
from .pagination import OptionalPageNumberPagination
from .report import build_report, build_trend
from rest_framework.exceptions import ValidationError
from .serializers import CommentSerializer, PostSerializer, PracticeSessionSerializer

def post_list(request):
    posts = Post.objects.filter(
        published_date__lte=timezone.now()
    ).order_by('published_date')
    return render(request, 'blog/post_list.html', {'posts': posts})

def post_detail(request, pk):
    post = get_object_or_404(Post, pk=pk)
    return render(request, 'blog/post_detail.html', {'post': post})

@login_required
def post_new(request):
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            post.published_date = timezone.now()
            post.save()
            return redirect('post_detail', pk=post.pk)
    else:
        form = PostForm()
    return render(request, 'blog/post_edit.html', {'form': form})

@login_required
def post_edit(request, pk):
    post = get_object_or_404(Post, pk=pk)
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES, instance=post)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            post.published_date = timezone.now()
            post.save()
            return redirect('post_detail', pk=post.pk)
    else:
        form = PostForm(instance=post)
    return render(request, 'blog/post_edit.html', {'form': form})

def js_test(request):
    return render(request, 'blog/js_test.html', {})

class IsAuthorOrReadOnly(permissions.BasePermission):
    """조회는 누구나, 수정·삭제는 작성자만"""
    message = '작성자만 수정·삭제할 수 있습니다.'

    def has_object_permission(self, request, view, obj):
        return request.method in permissions.SAFE_METHODS or obj.author_id == request.user.id


class LoginToken(ObtainAuthToken):
    """아이디/비밀번호 → 토큰. 앱 표시용으로 사용자 id·이름도 함께 돌려준다"""

    def post(self, request, *args, **kwargs):
        serializer = self.serializer_class(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data['user']
        token, _ = Token.objects.get_or_create(user=user)
        return Response({'token': token.key, 'user_id': user.pk, 'username': user.username})


class BlogImages(viewsets.ModelViewSet):
    queryset = Post.objects.all()
    serializer_class = PostSerializer
    permission_classes = [permissions.IsAuthenticated, IsAuthorOrReadOnly]
    pagination_class = OptionalPageNumberPagination  # ?page= 가 있을 때만 페이지네이션

    def get_queryset(self):
        # 최신 글이 먼저 오도록 정렬하고, 좋아요·댓글 수는 한 번의 쿼리로 함께 센다
        posts = (Post.objects.select_related('author')
                 .annotate(num_likes=Count('likes', distinct=True),
                           num_comments=Count('comments', distinct=True))
                 .order_by(F('published_date').desc(nulls_last=True), '-id'))
        # 인터뷰핏 F2 목록 필터: ?session=회차 id, ?habit=습관 종류 (둘 다 없으면 기존과 같다)
        params = self.request.query_params
        if params.get('session'):
            if not params['session'].isdigit():
                raise ValidationError({'session': '숫자여야 합니다.'})
            posts = posts.filter(session_id=int(params['session']))
        if params.get('habit'):
            posts = posts.filter(habit_type=params['habit'])
        return posts

    def perform_create(self, serializer):
        # author는 로그인한 사용자로 지정한다(클라이언트가 보낸 값은 무시).
        # 웹 목록(post_list)은 published_date <= now 인 글만 보여주므로,
        # API로 올린 글에 published_date가 없으면 현재 시각으로 채운다
        extra = {'author': self.request.user}
        if serializer.validated_data.get('published_date') is None:
            extra['published_date'] = timezone.now()
        serializer.save(**extra)

    def retrieve(self, request, *args, **kwargs):
        # 상세 조회할 때마다 조회수 +1 (동시 요청에도 안전하도록 DB에서 증가)
        Post.objects.filter(pk=kwargs['pk']).update(view_count=F('view_count') + 1)
        return super().retrieve(request, *args, **kwargs)

    @action(detail=True, methods=['post', 'delete'], permission_classes=[permissions.IsAuthenticated])
    def like(self, request, pk=None):
        """POST: 좋아요, DELETE: 좋아요 취소. 남의 글에도 누를 수 있다"""
        post = self.get_object()
        if request.method == 'POST':
            Like.objects.get_or_create(post=post, user=request.user)
        else:
            Like.objects.filter(post=post, user=request.user).delete()
        return Response({'is_liked': request.method == 'POST', 'like_count': post.likes.count()})

    @action(detail=True, methods=['get', 'post'], permission_classes=[permissions.IsAuthenticated])
    def comments(self, request, pk=None):
        """GET: 댓글 목록(오래된 순), POST: 댓글 작성"""
        post = self.get_object()
        context = self.get_serializer_context()
        if request.method == 'GET':
            comments = post.comments.select_related('author')
            return Response(CommentSerializer(comments, many=True, context=context).data)
        serializer = CommentSerializer(data=request.data, context=context)
        serializer.is_valid(raise_exception=True)
        serializer.save(post=post, author=request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class SessionViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                     mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """인터뷰핏 F2: 연습 회차 (/api_root/sessions/). 본인 회차만 보이고 다룰 수 있다

    POST   /sessions/          연습 시작. 진행 중인 회차가 있으면 먼저 종료한다
    PATCH  /sessions/{id}/     연습 종료 (question도 함께 바꿀 수 있다)
    POST   /sessions/{id}/end/ 연습 종료 (앱용, PATCH와 같은 동작)
    GET    /sessions/active/   진행 중 회차 1개, 없으면 204
    GET    /sessions/          본인 회차 목록 (최신순, 회차별 게시물 수)
    GET    /sessions/{id}/report/       F3 리포트: 습관별 횟수, 분당 횟수, 직전 회차 대비 증감
    GET    /sessions/trend/?limit=10    F3 추이: 끝난 회차 최근 N개의 분당 습관 횟수 (오래된 순)
    """
    TREND_DEFAULT = 10
    TREND_MAX = 50
    serializer_class = PracticeSessionSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'post', 'patch', 'head', 'options']

    def get_queryset(self):
        # 남의 회차는 목록에도 없고, id로 접근해도 404.
        # annotate(Count)를 쓰면 Meta.ordering이 적용되지 않으므로(Django 3.1+) 정렬을 직접 지정한다
        return (PracticeSession.objects.filter(author=self.request.user)
                .annotate(num_posts=Count('posts'))
                .order_by('-started_at', '-id'))

    def perform_create(self, serializer):
        PracticeSession.objects.filter(author=self.request.user, ended_at__isnull=True).update(
            ended_at=timezone.now())
        serializer.save(author=self.request.user)

    def perform_update(self, serializer):
        session = serializer.save()
        session.end()

    @action(detail=True, methods=['post'])
    def end(self, request, pk=None):
        """앱용 종료 경로. Android HttpURLConnection은 PATCH 메서드를 보낼 수 없어서(ProtocolException)
        같은 동작을 POST로도 제공한다"""
        session = self.get_object()
        session.end()
        return Response(self.get_serializer(session).data)

    @action(detail=False)
    def active(self, request):
        session = self.get_queryset().filter(ended_at__isnull=True).first()
        if session is None:
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(self.get_serializer(session).data)

    @action(detail=True)
    def report(self, request, pk=None):
        session = self.get_object()  # 남의 회차면 404
        return Response({'session': self.get_serializer(session).data, **build_report(session)})

    @action(detail=False)
    def trend(self, request):
        raw = request.query_params.get('limit', str(self.TREND_DEFAULT))
        if not raw.isdigit() or not 1 <= int(raw) <= self.TREND_MAX:
            raise ValidationError({'limit': f'1~{self.TREND_MAX} 사이의 숫자여야 합니다.'})
        return Response(build_trend(request.user, int(raw)))


class CommentViewSet(mixins.RetrieveModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """댓글 단건 조회·삭제 (삭제는 작성자만)"""
    queryset = Comment.objects.select_related('author')
    serializer_class = CommentSerializer
    permission_classes = [permissions.IsAuthenticated, IsAuthorOrReadOnly]