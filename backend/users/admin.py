from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class ChepriUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ('Profil', {'fields': ('sub', 'display_name', 'locale', 'avatar')}),
    )
    readonly_fields = ('sub',)
    list_display = ('username', 'email', 'display_name', 'is_staff')
