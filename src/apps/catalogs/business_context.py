from django.conf import settings

from apps.projects.models import Project
from config.demo_datasets import get_demo_dataset_business_context


def resolve_business_context(project: Project) -> str:
    """Return the business context applicable to the project."""
    if settings.PUBLIC_DEMO_MODE:
        return get_demo_dataset_business_context(
            project.data_source.demo_dataset_key,
        )

    return project.business_context
