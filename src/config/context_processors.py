from django.conf import settings


def public_demo_mode(request):
    """Expose the Public Demo mode to application templates."""
    return {
        "public_demo_mode": settings.PUBLIC_DEMO_MODE,
    }


def contact_information(request):
    """Expose public contact information to templates."""
    return {
        "contact_email": settings.CONTACT_EMAIL,
    }
