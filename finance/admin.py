from django.contrib import admin

from .models import Budget, CategoryRule, Transaction

admin.site.register(Transaction)
admin.site.register(CategoryRule)
admin.site.register(Budget)
