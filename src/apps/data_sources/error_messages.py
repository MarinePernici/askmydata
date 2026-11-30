from django.utils.translation import gettext as _

from apps.data_sources.exceptions import DataSourceConnectionError


def get_safe_interface_error_message(
    exc: DataSourceConnectionError,
) -> str:
    """Return a safe, translated data source connection error message."""
    message = str(exc)

    if message == "A demo dataset must be selected.":
        return _("A demo dataset must be selected.")

    if message == "Invalid demo dataset.":
        return _("Invalid demo dataset.")

    if message == "Unable to connect to the data source.":
        return _("Unable to connect to the data source.")

    if message == "The database user must have read-only permissions.":
        return _("The database user must have read-only permissions.")

    return _("Unable to configure the data source. Please try again.")
