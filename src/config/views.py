from django.conf import settings
from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.templatetags.static import static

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
