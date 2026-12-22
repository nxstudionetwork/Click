import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
application = get_wsgi_application()

# Load every URL route and view module now, while the server starts, instead of on the first request: otherwise the
# first visitor after each start (or each development reload) waits several seconds for the imports.
from django.urls import get_resolver  # noqa: E402

get_resolver().url_patterns
