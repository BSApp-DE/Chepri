from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.contrib.auth.models import Group

from .models import User

# Only superusers may touch privilege-bearing fields in the Django admin (it bypasses the group
# and account rules of the Chepri API, Issues #28/#30).
PRIVILEGE_FIELDS = ('is_superuser', 'is_staff', 'groups', 'user_permissions')


@admin.register(User)
class ChepriUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ('Profil', {'fields': ('sub', 'display_name', 'locale', 'avatar')}),
    )
    readonly_fields = ('sub',)
    list_display = ('username', 'email', 'display_name', 'is_staff')

    def get_readonly_fields(self, request, obj=None):
        fields = tuple(super().get_readonly_fields(request, obj))
        return fields if request.user.is_superuser else fields + PRIVILEGE_FIELDS


admin.site.unregister(Group)


@admin.register(Group)
class ChepriGroupAdmin(GroupAdmin):
    def get_readonly_fields(self, request, obj=None):
        fields = tuple(super().get_readonly_fields(request, obj))
        return fields if request.user.is_superuser else fields + ('permissions',)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser and super().has_delete_permission(request, obj)
