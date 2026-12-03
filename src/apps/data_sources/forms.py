from django import forms
from django.conf import settings

from config.demo_datasets import DEMO_DATASETS


class DataSourceForm(forms.Form):
    host = forms.CharField(max_length=255)
    port = forms.IntegerField(
        min_value=1,
        max_value=65535,
        initial=5432,
    )
    database = forms.CharField(max_length=255)
    username = forms.CharField(max_length=255)
    password = forms.CharField(
        widget=forms.PasswordInput,
    )


class DemoDataSourceForm(forms.Form):
    dataset = forms.ChoiceField(
        choices=[
            (dataset.key, f"{dataset.label} — {dataset.description}")
            for dataset in DEMO_DATASETS.values()
        ],
    )


def get_connection_parameters(form) -> dict:
    if settings.PUBLIC_DEMO_MODE:
        return {
            "demo_dataset_key": form.cleaned_data["dataset"],
        }

    return {
        field: form.cleaned_data[field]
        for field in (
            "host",
            "port",
            "database",
            "username",
            "password",
        )
    }
