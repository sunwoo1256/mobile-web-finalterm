from django.contrib import admin
from .models import Comment, Like, PracticeSession, Post


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ('title', 'author', 'habit_type', 'duration_sec', 'session', 'published_date')
    list_filter = ('habit_type',)


@admin.register(PracticeSession)
class PracticeSessionAdmin(admin.ModelAdmin):
    list_display = ('id', 'author', 'question', 'started_at', 'ended_at')


admin.site.register(Like)
admin.site.register(Comment)
