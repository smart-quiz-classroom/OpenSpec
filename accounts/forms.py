from django.contrib.auth.forms import UserCreationForm
from .models import Account


class RepresentativeForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = Account
        fields = ['username', 'first_name']
        labels = {'username': '代表帳號', 'first_name': '顯示名稱'}
