from django import forms
from .models import Badge
from .models import BadgeAssignment
from .models import Trip
from .models import ChecklistItem
from .models import Image
from .models import BingoAnswer
from .models import DayProgram
from .models import Tripper
from .models import Tribe
from .models import Question
from .models import Point
from .models import BingoCard
from .models import LogEntry
from .models import Link
from .models import Route
from .models import TripExpense
from .models import TripBudget
from .models import ScheduledItem
from .models import TripperDocument
from .models import TripDocument
from .models import ThingToDo
from .models import UserProfile
from django.contrib.auth.models import User
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth import get_user_model
from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Row, Column, Submit, HTML
from django.forms.models import BaseInlineFormSet, inlineformset_factory
from django.core.validators import MaxLengthValidator
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from django_select2.forms import Select2MultipleWidget, Select2Widget

from .utils import country_choices
import gpxpy
import zoneinfo

TZ_CHOICES = [("", _("— trip default —"))] + [
    (z, z) for z in sorted(zoneinfo.available_timezones())
]

class TripperForm(forms.ModelForm):
    class Meta:
        model = Tripper
        fields = ['photo','currency', 'home_location', 'home_location_lat', 'home_location_lon','dawarich_url', 'dawarich_api_key', 'immich_url', 'immich_api_key','ha_url', 'ha_token', 'ha_entity_id']
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['dawarich_url'].initial = 'https://your-dawarich-url.com/api/v1/points'
        self.fields['immich_url'].initial = 'https://your-immich-server.com'
        if not self.instance.pk or not self.instance.currency:
            self.fields['currency'].initial = settings.APP_CURRENCY

class TripperAdminForm(forms.ModelForm):
    class Meta:
        model = Tripper
        fields = ['is_trip_admin']


class ImageForm(forms.ModelForm):
    class Meta:
        model = Image
        fields = ['image']

    day_program = forms.ModelChoiceField(queryset=DayProgram.objects.all(), widget=forms.HiddenInput())


class BadgeForm(forms.ModelForm):
   ACHIEVEMENT_METHOD_CHOICES = [
        ('time_based', 'Time Based'),
        ('question_correct', 'Correct Answer to Question'),
        ('admin_assigned', 'Admin Assigned')
   ]

   achievement_method = forms.ChoiceField(
        choices=ACHIEVEMENT_METHOD_CHOICES,
        required=True
   )

   class Meta:
        model = Badge
        fields = ['name', 'image', 'achievement_method','assignment_date', 'tribe' ]
        widgets = {
           'assignment_date': forms.DateInput(attrs={'type':'date'}),
        }
   def clean(self):
        cleaned_data = super().clean()
        assignment_date = cleaned_data.get('assignment_date')
        achievement_method = cleaned_data.get('achievement_method')

        if achievement_method == 'time_based' and not assignment_date:
            self.add_error('assignment_date', 'Assignment date is required for time-based achievements.')
        if achievement_method == 'admin_assigned' and assignment_date:
            self.add_error('assignment_date', 'Assignment date should not be set for admin-assigned achievements.')
        if achievement_method == 'question_correct' and assignment_date:
            self.add_error('assignment_date', 'Assignment date should not be set for question-correct achievements.')
        return cleaned_data


class TripForm(forms.ModelForm):
    country_codes = forms.MultipleChoiceField(
        choices=country_choices(),
        required=False,
        widget=Select2MultipleWidget(attrs={'style': 'width:100%'})
    )

    class Meta:
        model = Trip
        fields = [
            'tribe', 'name', 'description',
            'date_from', 'date_to',
            'image', 'country_codes', 'use_expenses', 'use_facilmap'
        ]
        widgets = {
            'date_from': forms.DateInput(attrs={'type': 'date'}),
            'date_to': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        tribe = kwargs.pop('tribe', None)
        super().__init__(*args, **kwargs)

        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')

        if user:
            self.fields['tribe'].queryset = user.userprofile.tribes.all()
        if tribe:
            self.initial['tribe'] = tribe

        if self.instance.pk and self.instance.country_codes:
            self.initial['country_codes'] = [
                c.strip() for c in self.instance.country_codes.split(',')
            ]

    def save(self, commit=True):
        trip = super().save(commit=False)
        codes = self.cleaned_data.get('country_codes', [])
        trip.country_codes = ','.join(codes)
        if commit:
            trip.save()
        return trip


class TripUpdateForm(forms.ModelForm):
    country_codes = forms.MultipleChoiceField(
        choices=country_choices(),
        required=False,
        widget=Select2MultipleWidget(attrs={
            'class': 'form-control',
            'style': 'width:100%',
            'data-placeholder': 'Select…',
            'data-allow-clear': 'true',
        })
    )
    timezone_name = forms.ChoiceField(
        choices=TZ_CHOICES,
        required=False,
        label="Timezone of destination",
        help_text="Used for scheduled items without their own timezone, e.g. Asia/Tokyo.",
        widget=Select2Widget(attrs={
            'class': 'form-control',
            'style': 'width:100%',
            'data-placeholder': 'Select…',
            'data-allow-clear': 'true',
        })
    )

    class Meta:
        model = Trip
        fields = ['name', 'description', 'image', 'country_codes', 'timezone_name', 'use_expenses', 'use_facilmap']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance.pk and self.instance.country_codes:
            self.initial['country_codes'] = [
                c.strip() for c in self.instance.country_codes.split(',')
            ]

    def save(self, commit=True):
        trip = super().save(commit=False)
        codes = self.cleaned_data.get('country_codes', [])
        trip.country_codes = ','.join(codes)
        if commit:
            trip.save()
        return trip


class AddTrippersForm(forms.Form):
    users = forms.ModelMultipleChoiceField(
        queryset=User.objects.all(),
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label='Select Trippers'
    )

    def __init__(self, *args, **kwargs):
        tribe = kwargs.pop('tribe', None)
        trip = kwargs.pop('trip', None)
        super().__init__(*args, **kwargs)
        if tribe:
            self.fields['users'].queryset = User.objects.filter(userprofile__tribes=tribe).distinct()
            self.fields['users'].label = f'Select Trippers (Tribe: {tribe.name})'
        if trip:
            initial_trippers = trip.trippers.values_list('name', flat=True)
            initial_users = User.objects.filter(username__in=initial_trippers)
            self.initial['users'] = initial_users

class ChecklistItemForm(forms.ModelForm):
    class Meta:
        model = ChecklistItem
        fields = ['text', 'is_completed']

class AnswerForm(forms.Form):
    answer = forms.CharField(
        max_length=255,
        label="",
        widget=forms.TextInput(
            attrs={
                'placeholder': _('Your answer here...')
            }
        )
    )

class AnswerImageForm(forms.Form):
    answerimage = forms.ImageField()

class BingoCardForm(forms.ModelForm):
    class Meta:
        model = BingoCard
        fields = ['description', 'bingoimage' ]

class BingoAnswerForm(forms.ModelForm):
    class Meta:
        model = BingoAnswer
        fields = ['answerimage']


class CustomUserCreationForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta:
        model = get_user_model()
        fields = ('username', 'email', 'password1', 'password2')

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        if commit:
            user.save()
        return user


class TribeCreationForm(forms.ModelForm):
    class Meta:
        model = Tribe
        fields = ['name']


class DayProgramForm(forms.ModelForm):
    overnight_point = forms.ModelChoiceField(
        queryset=Point.objects.none(),
        required=False,
        label='Choose overnight location',
        help_text='Select existing location (type "bed")',
    )

    class Meta:
        model = DayProgram
        fields = ['description', 'tripdate', 'dayprogramnumber', 'necessary_info',
                  'possible_activities', 'overnight_point', 'overnight_location']
        widgets = {
            'tripdate': forms.DateInput(attrs={'type': 'date'}),
            'description': forms.TextInput(attrs={'maxlength': 50}),
            'overnight_location': forms.TextInput(attrs={'placeholder': 'Enter description of your overnight stay'}),
        }

    def __init__(self, *args, **kwargs):
        trip = kwargs.pop('trip', None)
        super().__init__(*args, **kwargs)
        self.fields['description'].validators.append(MaxLengthValidator(50))

        if trip:
            self.fields['overnight_point'].queryset = Point.objects.filter(trip=trip, marker_type='bed')

        if self.instance.pk:
            related_points = self.instance.points.filter(marker_type='bed')
            if related_points.exists():
                self.fields['overnight_point'].initial = related_points.first()

    def clean(self):
        cleaned_data = super().clean()
        point = cleaned_data.get('overnight_point')
        location = cleaned_data.get('overnight_location')

        if point and not location:
            cleaned_data['overnight_location'] = point.name
        return cleaned_data



class QuestionForm(forms.ModelForm):
    class Meta:
        model = Question
        fields = ['question_text', 'correct_answer', 'badge']
    def __init__(self, *args, **kwargs):
        dayprogram = kwargs.pop('dayprogram', None)
        super().__init__(*args, **kwargs)
        if dayprogram:
            tribe = dayprogram.trip.tribe
            self.fields['badge'].queryset = Badge.objects.filter(
                models.Q(level='global') |
                models.Q(level='tribal', tribe=tribe)
            )


class PointForm(forms.ModelForm):
    MARKER_TYPE_CHOICES = [
        ('default', 'Default'),
        ('bed', 'Bed'),
        ('restaurant', 'Restaurant')
    ]

    marker_type = forms.ChoiceField(
        choices=MARKER_TYPE_CHOICES,
        required=False
    )
    address = forms.CharField(
        label='Address',
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Enter Address...',
            'id': 'id_address'
        })
    )

    class Meta:
        model = Point
        fields = ['name', 'latitude', 'longitude', 'dayprograms', 'marker_type', 'address']
        widgets = {
            'dayprograms': forms.CheckboxSelectMultiple()
        }

    def __init__(self, *args, **kwargs):
        trip = kwargs.pop('trip', None)
        super(PointForm, self).__init__(*args, **kwargs)
        if trip:
            self.fields['dayprograms'].queryset = DayProgram.objects.filter(trip=trip).order_by('tripdate')

        self.helper = FormHelper()
        self.helper.layout = Layout(
            'name',
            Row(
                Column('latitude', css_class='col-md-6'),
                Column('longitude', css_class='col-md-6'),
            ),
            HTML('<label><input type="checkbox" id="toggle-address" checked> {}</label>'.format(_("Lookup via address"))),
            'address',
            'marker_type',
            'dayprograms',
            Submit('submit', _('Save Point'), css_class='btn'),
        )

class BadgeAssignmentForm(forms.ModelForm):
    class Meta:
        model = BadgeAssignment
        fields = ['badge']

    def __init__(self, *args, trip=None, tripper=None, **kwargs):
        super().__init__(*args, **kwargs)
        qs = Badge.objects.filter(level='tribal')
        # trip level filtering kan nog niet want bestaat nog niet in model
        if trip:
            qs = qs.filter(tribe=trip.tribe)

        if tripper and trip:
            already = BadgeAssignment.objects.filter(tripper=tripper, trip=trip).values_list('badge_id', flat=True)
            if self.instance and self.instance.pk:
                current_id = self.instance.badge_id
                already = [b for b in already if b != current_id]
            qs = qs.exclude(id__in=already)

        self.fields['badge'].queryset = qs

class BaseBadgeAssignmentFormSet(BaseInlineFormSet):
    def __init__(self, *args, **kwargs):
        self.trip = kwargs.pop('trip', None)
        self.tripper = kwargs.pop('tripper', None)
        super().__init__(*args, **kwargs)

    def _construct_form(self, i, **kwargs):
        kwargs['trip'] = self.trip
        kwargs['tripper'] = self.tripper
        return super()._construct_form(i, **kwargs)


BadgeAssignmentFormSet = inlineformset_factory(
    Tripper,
    BadgeAssignment,
    form=BadgeAssignmentForm,
    formset=BaseBadgeAssignmentFormSet,
    extra=1,
    can_delete=True
)

class LogEntryForm(forms.ModelForm):
    class Meta:
        model = LogEntry
        fields = ['dayprogram', 'logentry_text']
        widgets = {
            'dayprogram': forms.HiddenInput()
        }


class BadgeplusQForm(forms.ModelForm):
    class Meta:
        model = Badge
        fields = ['name', 'image']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['achievement_method'] = forms.CharField(widget=forms.HiddenInput(), initial='question_correct')
        self.fields['level'] = forms.CharField(widget=forms.HiddenInput(), initial='tribal')

class QuestionplusBForm(forms.ModelForm):
    class Meta:
        model = Question
        fields = ['question_text', 'correct_answer']

class LinkForm(forms.ModelForm):
    scheduled_item = forms.ModelChoiceField(
        queryset=ScheduledItem.objects.all(),
        required=False,
        empty_label="Choose Scheduled Item for this link/document (optional)",
        widget=forms.Select(attrs={'class': 'form-control'})
    )
    class Meta:
        model = Link
        fields = ['url', 'document','description', 'category', 'scheduled_item']
    def __init__(self, *args, **kwargs):
        dayprogram = kwargs.pop('dayprogram', None)
        super().__init__(*args, **kwargs)
        self.fields["document"].widget.attrs["accept"] = ".pdf,.txt,.png,.jpg,.jpeg"

        if dayprogram:
            self.fields['scheduled_item'].queryset = ScheduledItem.objects.filter(dayprogram=dayprogram)

    def clean_document(self):
        file = self.cleaned_data.get("document")

        if not file:
            return file

        allowed_extensions = (".pdf", ".txt", ".png", ".jpg", ".jpeg")

        if not file.name.lower().endswith(allowed_extensions):
            raise forms.ValidationError(
                "Allowed file types: PDF, TXT, PNG, JPG"
            )

        return file

class RouteForm(forms.ModelForm):
    class Meta:
        model = Route
        fields = ['dayprogram', 'description', 'gpx_file']

    def __init__(self, *args, **kwargs):
        trip = kwargs.pop('trip', None)
        super().__init__(*args, **kwargs)
        self.fields["gpx_file"].widget.attrs["accept"] = ".gpx"

        if trip:
            self.fields['dayprogram'].queryset = DayProgram.objects.filter(trip=trip)

    def clean_gpx_file(self):
        file = self.cleaned_data.get("gpx_file")

        if file and not file.name.lower().endswith(".gpx"):
            raise forms.ValidationError("Only GPX files allowed.")

        try:
            gpxpy.parse(file)
        except Exception:
            raise forms.ValidationError("Invalid GPX file.")

        return file

class SuggestionForm(forms.Form):
    suggestion = forms.CharField(widget=forms.Textarea, label='')

class TripExpenseForm(forms.ModelForm):
    class Meta:
        model = TripExpense
        fields = ['description', 'amount', 'currency', 'date', 'receipt', 'category', 'split_among']
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date'}),
            'split_among': forms.CheckboxSelectMultiple,
        }

    def __init__(self, *args, trip=None, **kwargs):
        super().__init__(*args, **kwargs)

        if trip:
            self.fields['split_among'].queryset = trip.trippers.all()
            self.fields['split_among'].required = False
            self.fields['split_among'].help_text = "Select which trippers should share this expense."

        if 'currency' not in self.data and not self.instance.pk:
            self.fields['currency'].initial = settings.APP_CURRENCY

        for field in self.fields.values():
            field.widget.attrs.update({'class': 'form-control'})
            if isinstance(field.widget, forms.CheckboxSelectMultiple):
                field.widget.attrs.update({'class': 'form-check-input'})

    def clean_currency(self):
        currency = self.cleaned_data.get('currency')
        if currency:
            return currency.upper()
        return currency





class UserUpdateForm(forms.ModelForm):
    new_password = forms.CharField(
        label="New Password",
        widget=forms.PasswordInput(attrs={'placeholder': 'Enter new password'}),
        required=False
    )
    confirm_password = forms.CharField(
        label="Confirm Password",
        widget=forms.PasswordInput(attrs={'placeholder': 'Confirm new password'}),
        required=False
    )

    class Meta:
        model = User
        fields = ['username', 'email']
        widgets = {
            'username': forms.TextInput(attrs={'readonly': 'readonly'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        new_password = cleaned_data.get("new_password")
        confirm_password = cleaned_data.get("confirm_password")

        if new_password and new_password != confirm_password:
            raise ValidationError("Passwords do not match.")
        return cleaned_data


class ScheduledItemForm(forms.ModelForm):
    start_timezone = forms.ChoiceField(choices=TZ_CHOICES, required=False, label=_("Timezone"))
    end_timezone = forms.ChoiceField(choices=TZ_CHOICES, required=False, label=_("Timezone"))

    class Meta:
        model = ScheduledItem
        fields = [
            'description',
            'category',
            'transportation_type',
            'start_time',
            'start_timezone',
            'end_time',
            'end_timezone',
            'start_address',
            'end_address',
        ]
        widgets = {
            'start_time': forms.TimeInput(attrs={'type': 'time', 'class': 'form-control'}),
            'end_time': forms.TimeInput(attrs={'type': 'time', 'class': 'form-control'}),
            'start_address': forms.TextInput(attrs={'class': 'form-control'}),
            'end_address': forms.TextInput(attrs={'class': 'form-control'}),
            'category': forms.Select(attrs={'class': 'form-control'}),
            'transportation_type': forms.Select(attrs={'class': 'form-control'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')

class ScheduledItemFlightForm(ScheduledItemForm):
    class Meta(ScheduledItemForm.Meta):
        fields = [f for f in ScheduledItemForm.Meta.fields
                  if f not in ('category', 'transportation_type')]
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['start_timezone'].required = True
        self.fields['end_timezone'].required = True

from pathlib import Path
from django import forms
from django.core.files.uploadedfile import UploadedFile

MAX_SIZE = 10 * 1024 * 1024  # 10 MB

SIGNATURES = {
    ".pdf": b"%PDF-",
    ".png": b"\x89PNG\r\n\x1a\n",
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
}

class TripperDocumentForm(forms.ModelForm):
    class Meta:
        model = TripperDocument
        fields = ['document', 'description', 'category']
        widgets = {
            'description': forms.TextInput(
                attrs={'placeholder': 'documentdescription...'}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["document"].widget.attrs["accept"] = (
            ".pdf,.txt,.png,.jpg,.jpeg"
        )

    def clean_document(self):
        file = self.cleaned_data.get("document")

        if not file:
            return file

        if file.size > MAX_SIZE:
            raise forms.ValidationError("Filesize max 10 MB.")

        ext = Path(file.name).suffix.lower()

        if ext != ".txt" and ext not in SIGNATURES:
            raise forms.ValidationError(
                "Allowed: PDF, TXT, PNG, JPG."
            )

        file.seek(0)
        data = file.read()
        file.seek(0)

        if ext == ".txt":
            try:
                data.decode("utf-8")
            except UnicodeDecodeError:
                raise forms.ValidationError("Not a valid UTF-8 textfile.")
            if b"\x00" in data:
                raise forms.ValidationError("Not a textfile.")
        elif not data.startswith(SIGNATURES[ext]):
            raise forms.ValidationError("Content is not matching extension.")

        return file

class ScheduledItemSelect(forms.Select):
    def create_option(self, name, value, *args, **kwargs):
        option = super().create_option(name, value, *args, **kwargs)
        if value:
            option['attrs']['data-day'] = value.instance.dayprogram_id
        return option

class TripDocumentForm(forms.Form):
    title = forms.CharField(max_length=200, required=False, label="Title")
    url = forms.URLField(required=False, label="Link")
    document = forms.FileField(required=False, label="File")
    category = forms.ChoiceField(
        choices=Link.CATEGORY_CHOICES, required=False,
        label="Category"
    )
    day = forms.ModelChoiceField(
        queryset=DayProgram.objects.none(), required=False,
        label="Day", empty_label="All days of the trip",
    )
    scheduled_item = forms.ModelChoiceField(
        queryset=ScheduledItem.objects.none(), required=False,
        label="Scheduled item", empty_label="No scheduled item (optional)",
        widget=ScheduledItemSelect,
    )
    def __init__(self, *args, trip, kind=None, **kwargs):
        super().__init__(*args, **kwargs)
        days = DayProgram.objects.filter(trip=trip).order_by('tripdate')
        self.fields['day'].queryset = days
        self.fields['day'].label_from_instance = lambda d: f"{d.tripdate:%d-%m}"

        if kind == 'link':
            del self.fields['document']
        elif kind == 'file':
            del self.fields['url']

        self.fields['scheduled_item'].queryset = ScheduledItem.objects.filter(
            dayprogram__trip=trip
        ).select_related('dayprogram').order_by('dayprogram__tripdate', 'pk')
        self.fields['scheduled_item'].label_from_instance = (
            lambda i: f"{i.dayprogram.tripdate:%d-%m} {i}"
        )
        if 'document' in self.fields:
            self.fields['document'].widget.attrs['accept'] = ".pdf,.txt,.png,.jpg,.jpeg"

    def clean_document(self):
        file = self.cleaned_data.get('document')
        if not isinstance(file, UploadedFile):
            return file

        if file.size > MAX_SIZE:
            raise forms.ValidationError("Filesize max 10 MB.")

        ext = Path(file.name).suffix.lower()
        if ext != ".txt" and ext not in SIGNATURES:
            raise forms.ValidationError("Allowed: PDF, TXT, PNG, JPG.")

        file.seek(0)
        data = file.read()
        file.seek(0)

        if ext == ".txt":
            try:
                data.decode("utf-8")
            except UnicodeDecodeError:
                raise forms.ValidationError("Not a valid UTF-8 textfile.")
            if b"\x00" in data:
                raise forms.ValidationError("Not a textfile.")
        elif not data.startswith(SIGNATURES[ext]):
            raise forms.ValidationError("Content is not matching extension.")

        return file

    def clean(self):
        cleaned = super().clean()
        item = cleaned.get('scheduled_item')
        if item:
            if not cleaned.get('day'):
                cleaned['day'] = item.dayprogram
            elif cleaned['day'] != item.dayprogram:
                self.add_error('scheduled_item', "This item belongs to another day.")
        if not any(cleaned.get(f) for f in ('url', 'document', 'content')) \
                and 'document' not in self.errors:
            raise forms.ValidationError("Add a link or file.")
        if cleaned.get('day') and not (cleaned.get('url') or cleaned.get('document')) \
                and not self.errors:
            raise forms.ValidationError("Choose a link or file for a specific day.")
        return cleaned

    def save(self, trip, user):
        d = self.cleaned_data
        if d['day']:
            return Link.objects.create(
                dayprogram=d['day'],
                url=d.get('url', '') or None,
                document=d.get('document'),
                description="\n".join(filter(None, [d['title'], d['content']])),
                category=d['category'],
                scheduled_item=d.get('scheduled_item'),
            )
        file = d.get('document')
        return TripDocument.objects.create(
            trip=trip,
            title=d['title'] or (file.name if file else "Note"),
            content=d['content'],
            url=d.get('url', ''),
            category=d['category'],
            document=file,
            created_by=user,
            scheduled_item=d.get('scheduled_item'),
        )

class LinkEditForm(LinkForm):
    clean_document = TripDocumentForm.clean_document

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get('url') and not cleaned.get('document') and not self.errors:
            raise forms.ValidationError("Add a link or file.")
        return cleaned

class TripDocumentEditForm(forms.ModelForm):
    clean_document = TripDocumentForm.clean_document

    class Meta:
        model = TripDocument
        fields = ['title', 'content', 'url', 'document', 'category']

from .models import TripOutline, TripOutlineItem

class TripOutlineForm(forms.ModelForm):
    class Meta:
        model = TripOutline
        fields = ["name"]

class TripOutlineItemForm(forms.ModelForm):
    class Meta:
        model = TripOutlineItem
        fields = ["sequence", "description", "overnightlocation", "latitude", "longitude", "radius"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["sequence"].required = False
        self.fields["radius"].required = False
        # Default values
        if self.instance.pk is None:
            self.fields["sequence"].initial = 1
            self.fields["radius"].initial = 100
            self.fields["latitude"].initial = 0
            self.fields["longitude"].initial = 0

TripOutlineItemFormSet = inlineformset_factory(
    TripOutline,
    TripOutlineItem,
    form=TripOutlineItemForm,
    fields=["sequence", "description", "overnightlocation", "latitude", "longitude", "radius"],
    extra=0,
    can_delete=True
)



class CreateTripFromItineraryForm(forms.Form):
    tribe = forms.ModelChoiceField(queryset=Tribe.objects.none())
    start_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))

    def __init__(self, *args, **kwargs):
        user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)

        if user:
            self.fields["tribe"].queryset = Tribe.objects.filter(members__user=user)



class TripBudgetForm(forms.ModelForm):
    class Meta:
        model = TripBudget
        fields = ['category', 'amount',  'currency']


class ThingToDoForm(forms.ModelForm):
    assign_to_this_day = forms.BooleanField(required=False, initial=False, label=_("Assign to this day"))

    class Meta:
        model = ThingToDo
        fields = ['short_description', 'more_info', 'latitude', 'longitude', 'overnight_location']
        widgets = {
            'more_info': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        trip = kwargs.pop('trip', None)
        dayprogram = kwargs.pop('dayprogram', None)
        super().__init__(*args, **kwargs)
        self.fields['short_description'].validators.append(MaxLengthValidator(50))

        if not dayprogram:
            del self.fields['assign_to_this_day']

        if trip:
            locations = (
                DayProgram.objects
                .filter(trip=trip)
                .exclude(overnight_location__isnull=True)
                .exclude(overnight_location='')
                .values_list('overnight_location', flat=True)
                .distinct()
                .order_by('overnight_location')
            )
            self.fields['overnight_location'] = forms.ChoiceField(
                choices=[('', '---------')] + [(loc, loc) for loc in locations],
                required=False
            )

        layout_fields = [
            'short_description',
            'more_info',
            Row(
                Column('latitude', css_class='form-group col-md-6 mb-0'),
                Column('longitude', css_class='form-group col-md-6 mb-0'),
                css_class='form-row'
            ),
            HTML('<div id="address-section" class="address-field"><label><input type="checkbox" id="toggle-address" checked> {}</label><div id="address-field-container"><input type="text" id="id_address" placeholder="Enter address..."><div id="address-results"></div></div></div>'.format(_("Lookup via address"))),
            'overnight_location',
        ]
        if dayprogram:
            layout_fields.append('assign_to_this_day')

        layout_fields.append(Submit('submit', _('Save'), css_class='btn'))

        self.helper = FormHelper()
        self.helper.layout = Layout(*layout_fields)



class UserProfilePreferencesForm(forms.ModelForm):
    class Meta:
        model = UserProfile
        fields = ['preferred_itinerary_view', 'preferred_map_view']
        widgets = {
            'preferred_itinerary_view': forms.RadioSelect,
            'preferred_map_view': forms.RadioSelect,
        }
