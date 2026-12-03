from django import forms
from django.conf import settings


class ProjectInfoForm(forms.Form):
    name = forms.CharField(max_length=255)
    description = forms.CharField(
        required=False,
        widget=forms.Textarea,
    )


class BusinessContextForm(forms.Form):
    business_context = forms.CharField(
        max_length=2000,
        required=False,
        widget=forms.Textarea,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if settings.PUBLIC_DEMO_MODE:
            self.fields.pop("business_context")


class ProjectForm(ProjectInfoForm, BusinessContextForm):
    pass
