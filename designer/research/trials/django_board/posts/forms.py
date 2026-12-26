from typing import ClassVar

from django import forms

from .models import Post


class Message(forms.ModelForm):
    class Meta:
        model = Post
        fields = ("email", "text")
        widgets: ClassVar = {"text": forms.Textarea(attrs={"rows": 3})}
