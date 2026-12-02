from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User


class SignupForm(UserCreationForm):
    # Required because alerts are delivered by email.
    email = forms.EmailField(label="Email", help_text="Njoftimet për tërmetet dërgohen këtu.")

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Ky email është i regjistruar tashmë.")
        return email
