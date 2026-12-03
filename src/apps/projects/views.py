import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _

from apps.authentication.exceptions import UsageLimitExceededError
from apps.authentication.usage_limits import UsageLimitService
from apps.catalogs.business_context import resolve_business_context
from apps.data_sources.error_messages import get_safe_interface_error_message
from apps.data_sources.exceptions import DataSourceConnectionError
from apps.data_sources.forms import (
    DataSourceForm,
    DemoDataSourceForm,
    get_connection_parameters,
)
from apps.data_sources.models import DataSource
from apps.data_sources.services import DataSourceService

from .exceptions import (
    ArchivedProjectError,
    InvalidProjectStateError,
)
from .forms import ProjectForm, ProjectInfoForm
from .models import Project
from .services import ProjectService

logger = logging.getLogger(__name__)


@login_required
def project_list(request):
    projects = ProjectService().list_for_user(request.user)

    active_projects = projects.filter(
        status__in=[
            Project.Status.READY,
            Project.Status.REGENERATING_CATALOG,
        ]
    )

    setup_projects = projects.filter(
        status__in=[
            Project.Status.DRAFT,
            Project.Status.CONFIGURING,
            Project.Status.BUILDING_CATALOG,
        ]
    )

    setup_project_items = [
        {
            "project": project,
            "setup_url_name": ProjectService().get_setup_url_name(project),
        }
        for project in setup_projects
    ]

    archived_projects = projects.filter(
        status=Project.Status.ARCHIVED,
    )

    return render(
        request,
        "projects/project_list.html",
        {
            "projects": projects,
            "active_projects": active_projects,
            "setup_projects": setup_projects,
            "setup_project_items": setup_project_items,
            "archived_projects": archived_projects,
        },
    )


@login_required
def project_create(request):
    demo_mode = settings.PUBLIC_DEMO_MODE

    data_source_form_class = DemoDataSourceForm if demo_mode else DataSourceForm

    if request.method == "POST":
        project_form = ProjectInfoForm(request.POST)
        data_source_form = data_source_form_class(request.POST)

        project_is_valid = project_form.is_valid()
        data_source_is_valid = data_source_form.is_valid()

        if project_is_valid and data_source_is_valid:
            usage_service = UsageLimitService()
            project_service = ProjectService()
            data_source_service = DataSourceService()

            try:
                usage_service.ensure_project_creation_allowed(
                    request.user,
                )

                connection_parameters = get_connection_parameters(
                    data_source_form,
                )

                config = data_source_service.resolve_connection_config(
                    **connection_parameters,
                )

                data_source_service.validate_connection(config)

                with transaction.atomic():
                    owner = (
                        get_user_model()
                        .objects.select_for_update()
                        .get(pk=request.user.pk)
                    )

                    usage_service.ensure_project_creation_allowed(
                        owner,
                    )

                    project = project_service.create(
                        owner=owner,
                        name=project_form.cleaned_data["name"],
                        description=project_form.cleaned_data["description"],
                    )

                    data_source_service.persist_validated_connection(
                        project=project,
                        config=config,
                        demo_dataset_key=connection_parameters.get(
                            "demo_dataset_key",
                        ),
                    )

            except UsageLimitExceededError as exc:
                project_form.add_error(None, str(exc))

            except ImproperlyConfigured:
                if not demo_mode:
                    raise
                logger.exception(
                    "Demo dataset configuration is incomplete.",
                    extra={
                        "event": "demo_dataset.configuration_error",
                    },
                )

                data_source_form.add_error(
                    None,
                    _("The selected demo dataset is temporarily unavailable."),
                )

            except DataSourceConnectionError as exc:
                data_source_form.add_error(
                    None,
                    get_safe_interface_error_message(exc),
                )

            else:
                return redirect(
                    "catalog-scope",
                    project_id=project.id,
                )

    else:
        project_form = ProjectInfoForm()
        data_source_form = data_source_form_class()

    return render(
        request,
        "projects/project_setup.html",
        {
            "project_form": project_form,
            "data_source_form": data_source_form,
            "creation_mode": True,
            "demo_mode": demo_mode,
        },
    )


@login_required
def project_detail(request, project_id):
    try:
        project = ProjectService().get_for_user(
            project_id=project_id,
            user=request.user,
        )
    except Project.DoesNotExist:
        raise Http404

    return redirect(
        "data-overview",
        project_id=project.id,
    )


@login_required
def project_update(request, project_id):
    service = ProjectService()

    try:
        project = service.get_for_user(
            project_id=project_id,
            user=request.user,
        )
    except Project.DoesNotExist:
        raise Http404

    if request.method == "POST":
        try:
            service.ensure_writable(project)
        except ArchivedProjectError:
            return redirect(
                "project-update",
                project_id=project.id,
            )

        form = ProjectForm(request.POST)

        if form.is_valid():
            service.update(
                project=project,
                name=form.cleaned_data["name"],
                description=form.cleaned_data["description"],
                business_context=form.cleaned_data.get(
                    "business_context",
                ),
            )

            return redirect(
                "project-detail",
                project_id=project.id,
            )

    else:
        form = ProjectForm(
            initial={
                "name": project.name,
                "description": project.description,
                "business_context": project.business_context,
            }
        )

    demo_mode = settings.PUBLIC_DEMO_MODE
    business_context = ""

    if demo_mode:
        try:
            business_context = resolve_business_context(project)
        except (DataSource.DoesNotExist, ValueError):
            business_context = ""

    return render(
        request,
        "projects/project_update.html",
        {
            "project": project,
            "form": form,
            "demo_mode": demo_mode,
            "business_context": business_context,
        },
    )


@login_required
def project_archive(request, project_id):
    service = ProjectService()

    try:
        project = service.get_for_user(
            project_id=project_id,
            user=request.user,
        )
    except Project.DoesNotExist:
        raise Http404

    if request.method == "POST":
        try:
            service.archive(project)
        except InvalidProjectStateError:
            raise Http404

        return redirect("project-list")

    raise Http404


@login_required
def project_restore(request, project_id):
    service = ProjectService()

    try:
        project = service.get_for_user(
            project_id=project_id,
            user=request.user,
        )
    except Project.DoesNotExist:
        raise Http404

    if request.method == "POST":
        try:
            service.restore(project)
        except InvalidProjectStateError:
            raise Http404

        return redirect(
            "project-detail",
            project_id=project.id,
        )

    raise Http404


@login_required
def project_delete(request, project_id):
    service = ProjectService()

    try:
        project = service.get_for_user(
            project_id=project_id,
            user=request.user,
        )
    except Project.DoesNotExist:
        raise Http404

    if request.method == "POST":
        try:
            service.delete_incomplete(project)
        except InvalidProjectStateError:
            raise Http404

        return redirect("project-list")

    raise Http404
