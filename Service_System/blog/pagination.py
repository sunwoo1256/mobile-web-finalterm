from rest_framework.pagination import PageNumberPagination


class OptionalPageNumberPagination(PageNumberPagination):
    """?page= 가 있을 때만 페이지 단위로 나눠 준다.

    - /api_root/Post/          → 지금처럼 전체 배열 [ {...}, {...} ]  (기존 앱 파싱 그대로)
    - /api_root/Post/?page=2   → {"count", "next", "previous", "results": [...]}
    - ?page_size=N 으로 한 페이지 개수를 바꿀 수 있다 (최대 100)
    """
    page_size = 10
    page_size_query_param = 'page_size'
    max_page_size = 100

    def paginate_queryset(self, queryset, request, view=None):
        if self.page_query_param not in request.query_params:
            return None  # None을 돌려주면 DRF가 페이지네이션 없이 전체 목록을 응답한다
        return super().paginate_queryset(queryset, request, view)
