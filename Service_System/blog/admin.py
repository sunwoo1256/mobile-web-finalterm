from django.contrib import admin
from .models import Comment, Like, Post


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ('title', 'author', 'habit_type', 'duration_sec', 'published_date')
    list_filter = ('habit_type',)


admin.site.register(Like)
admin.site.register(Comment)
