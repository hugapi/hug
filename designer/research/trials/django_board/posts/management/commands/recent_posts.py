import json

from django.core.management.base import BaseCommand, CommandError

from ...models import recent_posts


class Command(BaseCommand):
    help = "Read public posts newest first"

    def add_arguments(self, parser):
        parser.add_argument("--cursor", type=int)
        parser.add_argument("--limit", type=int, default=20)

    def handle(self, *, cursor, limit, **options):
        if cursor is not None and not 0 < cursor < 2**63:
            raise CommandError("Invalid cursor.")
        if not 1 <= limit <= 100:
            raise CommandError("Choose a limit from 1 to 100.")
        return json.dumps(recent_posts(cursor, limit))
