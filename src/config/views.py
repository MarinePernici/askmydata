from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import DatabaseError, connection
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.views.decorators.http import require_safe

from config.demo_datasets import DEMO_DATASETS
from config.health import is_demo_database_available


def landing(request):
    return render(request, "landing.html")


def health_live(request):
    return JsonResponse({"status": "ok"})


def health_ready(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        return JsonResponse({"status": "unavailable"}, status=503)

    if settings.PUBLIC_DEMO_MODE and not is_demo_database_available():
        return JsonResponse({"status": "unavailable"}, status=503)

    return JsonResponse({"status": "ok"})


def favicon(request):
    """Redirect favicon requests to the static icon."""
    return redirect(static("images/favicon.ico"))


@require_safe
def demo_datasets(request):
    """Display information about the available Public Demo datasets."""
    if not settings.PUBLIC_DEMO_MODE:
        raise Http404

    return _demo_datasets_page(request)


@login_required
def _demo_datasets_page(request):
    dataset_order = ("pagila", "olist", "badminton", "eeg")
    dataset_key = request.GET.get("dataset", dataset_order[0])

    if dataset_key not in DEMO_DATASETS:
        raise Http404

    datasets = [
        {
            "key": key,
            "label": DEMO_DATASETS[key].label,
        }
        for key in dataset_order
    ]

    return render(
        request,
        "datasets/index.html",
        {
            "datasets": datasets,
            "active_dataset": dataset_key,
            "dataset_template": f"datasets/_{dataset_key}.html",
        },
    )
