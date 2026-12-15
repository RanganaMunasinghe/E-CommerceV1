"""Customer list for /manage/ (see docs/ARCHITECTURE.md, "Staff dashboard
and roles"). Shop Manager only."""

from django.core.paginator import Paginator

from apps.accounts import selectors
from apps.core.dashboard.decorators import shop_manager_required
from apps.core.dashboard.utils import render_manage

PAGE_SIZE = 25


@shop_manager_required
def customer_list(request):
    customers = selectors.customers_with_order_counts()
    page = Paginator(customers, PAGE_SIZE).get_page(request.GET.get("page"))
    return render_manage(request, "manage/customers/list.html", {"page_obj": page})
