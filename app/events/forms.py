from __future__ import annotations

from django import forms
from django.utils.text import slugify

from core.s3_client import ALLOWED_COVER_CONTENT_TYPES

CATEGORY_CHOICES = [
    ("meetup", "Митап"),
    ("lecture", "Лекция"),
    ("hackathon", "Хакатон"),
    ("workshop", "Воркшоп"),
    ("other", "Другое"),
]

STATUS_CHOICES = [
    ("DRAFT", "Черновик"),
    ("PUBLISHED", "Опубликовано"),
    ("ARCHIVED", "Архив"),
]

MAX_COVER_BYTES = 5 * 1024 * 1024


class OrganizerLoginForm(forms.Form):
    email = forms.EmailField(label="Email организатора")
    password = forms.CharField(label="Пароль", widget=forms.PasswordInput)


class EventForm(forms.Form):
    title = forms.CharField(label="Название мероприятия", max_length=160)
    slug = forms.SlugField(
        label="Короткий адрес страницы",
        max_length=120,
        required=False,
        help_text="Оставьте пустым, чтобы сформировать автоматически из названия.",
    )
    category = forms.ChoiceField(label="Категория", choices=CATEGORY_CHOICES)
    venue = forms.CharField(label="Площадка / адрес", max_length=200)
    starts_at = forms.DateTimeField(
        label="Дата и время начала",
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"],
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
    )
    capacity = forms.IntegerField(label="Лимит мест", min_value=1, max_value=100000)
    status = forms.ChoiceField(label="Статус публикации", choices=STATUS_CHOICES)
    description = forms.CharField(
        label="Описание программы",
        widget=forms.Textarea(attrs={"rows": 5}),
    )
    cover = forms.FileField(
        label="Обложка события",
        help_text="Форматы JPEG, PNG или WebP, не более 5 МБ.",
        required=False,
    )

    def clean_slug(self) -> str:
        raw_slug = self.cleaned_data.get("slug", "").strip()
        if raw_slug:
            return slugify(raw_slug, allow_unicode=False)
        return ""

    def clean_cover(self):
        file_obj = self.cleaned_data.get("cover")
        if not file_obj:
            return None
        if file_obj.size > MAX_COVER_BYTES:
            raise forms.ValidationError("Размер обложки не должен превышать 5 МБ.")
        content_type = getattr(file_obj, "content_type", "")
        if content_type not in ALLOWED_COVER_CONTENT_TYPES:
            raise forms.ValidationError("Допустимы только изображения JPEG, PNG или WebP.")
        return file_obj
