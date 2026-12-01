from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

class Post(models.Model):
    # 인터뷰핏 F1: Edge가 감지한 비언어 습관 종류 (Edge habit.py의 값과 같다)
    HABIT_CHOICES = [
        ('gaze_away', '시선 이탈'),
        ('head_down', '고개 숙임'),
        ('face_touch', '얼굴 만지기'),
        ('phone', '휴대폰 보기'),
    ]

    author = models.ForeignKey('auth.User', on_delete=models.CASCADE)
    title = models.CharField(max_length=200)
    text = models.TextField()
    created_date = models.DateTimeField(default=timezone.now)
    published_date = models.DateTimeField(blank=True, null=True)
    image = models.ImageField(upload_to='images/%Y/%m/%d/', default='images/default_error.png')
    view_count = models.PositiveIntegerField(default=0)
    # 습관 게시물이 아니면(기본 모드, 앱 업로드) 둘 다 비어 있다
    habit_type = models.CharField(max_length=20, choices=HABIT_CHOICES, blank=True, null=True)
    duration_sec = models.FloatField(blank=True, null=True, validators=[MinValueValidator(0)])

    def publish(self):
        self.published_date = timezone.now()
        self.save()

    def __str__(self):
        return self.title


class Like(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='likes')
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, related_name='likes')
    created_date = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['post', 'user'], name='unique_like_per_user'),
        ]

    def __str__(self):
        return f'{self.user} ♥ {self.post}'


class Comment(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='comments')
    author = models.ForeignKey('auth.User', on_delete=models.CASCADE, related_name='comments')
    text = models.TextField()
    created_date = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['created_date', 'id']

    def __str__(self):
        return f'{self.author}: {self.text}'
