from __future__ import annotations

from django import forms


class RegistrationCreateForm(forms.Form):
    full_name = forms.CharField(label="Имя и фамилия", max_length=120)
    email = forms.EmailField(label="Email", max_length=160)
    comment = forms.CharField(
        label="Комментарий (необязательно)",
        max_length=250,
        required=False,
    )


class RegistrationUpdateForm(forms.Form):
    full_name = forms.CharField(label="Имя и фамилия", max_length=120)
    comment = forms.CharField(
        label="Комментарий или организация",
        max_length=250,
        required=False,
    )


class CheckinForm(forms.Form):
    ticket_code = forms.CharField(
        label="Код билета",
        max_length=40,
        widget=forms.TextInput(
            attrs={
                "placeholder": "TMT-7K9P-2X4M",
                "autofocus": "autofocus",
                "autocomplete": "off",
                "class": "code-input",
            }
        ),
    )

    def clean_ticket_code(self) -> str:
        return self.cleaned_data["ticket_code"].strip().upper()
