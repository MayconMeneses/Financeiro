from datetime import date

from django.utils import timezone


def hoje() -> date:
    """A data de Brasília, não a do servidor."""
    return timezone.localdate()
