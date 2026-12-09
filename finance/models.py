"""Database models. Every row belongs to one user, so each person only ever sees their own data.

Money is stored as integer cents so totals never drift.
"""
from django.conf import settings
from django.db import models


class Transaction(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="transactions")
    date = models.DateField()
    description = models.CharField(max_length=120)
    amount_cents = models.BigIntegerField()          # negative = money out, positive = money in
    category = models.CharField(max_length=40, null=True, blank=True)  # manual override, if any

    class Meta:
        ordering = ["date", "id"]
        indexes = [models.Index(fields=["user", "date"])]

    def __str__(self):
        return f"{self.date} {self.description} {self.amount_cents / 100:.2f}"


class CategoryRule(models.Model):
    """A pattern the classifier learned from one of the user's manual corrections."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="category_rules")
    pattern = models.CharField(max_length=120)
    category = models.CharField(max_length=40)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "pattern"], name="unique_rule_per_user")]

    def __str__(self):
        return f"{self.pattern} -> {self.category}"


class Budget(models.Model):
    """A monthly spending limit for one category."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="budgets")
    category = models.CharField(max_length=40)
    amount_cents = models.BigIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "category"], name="unique_budget_per_user")]

    def __str__(self):
        return f"{self.category}: {self.amount_cents / 100:.2f}"
