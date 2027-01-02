"""Disposable Flask-Admin to Django Admin trial, run once per process."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from wsgiref.simple_server import make_server

from effectport import transfer_insert
from effectport.record import Recorder
from effectport.screen import browser


@contextmanager
def serve(app, db, count):
    with make_server("127.0.0.1", 0, app) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield SimpleNamespace(origin=f"http://127.0.0.1:{server.server_port}", db=db, mail=count)
        finally:
            server.shutdown()
            thread.join()


def demonstrate(folder):
    from flask import Flask
    from flask_admin import Admin
    from flask_admin.contrib.sqla import ModelView
    from sqlalchemy import Column, Integer, String, create_engine
    from sqlalchemy.orm import declarative_base, scoped_session, sessionmaker

    base = declarative_base()
    class Team(base):
        __tablename__ = "teams"
        id = Column(Integer, primary_key=True)
        name = Column(String(100), nullable=False)

    db = Path(folder) / "source.db"
    engine = create_engine(f"sqlite:///{db}")
    base.metadata.create_all(engine)
    session = scoped_session(sessionmaker(bind=engine))
    app = Flask(__name__)
    app.secret_key = "local-fixture"
    Admin(app).add_view(ModelView(Team, session, name="Teams"))
    with serve(app, db, lambda: 0) as source, browser(source.origin) as page:
        # This synthetic Flask model has no mail transport.
        recorder = Recorder(page, db, mail=source.mail)
        recorder.screen.open("/admin/")
        recorder.start()
        page.get_by_role("link", name="Teams", exact=True).click()
        page.get_by_role("link", name="Create", exact=True).click()
        page.get_by_role("textbox", name="Name").fill("Training team")
        page.get_by_role("button", name="Save", exact=True).click()
        result = recorder.stop()
    engine.dispose()
    return result


@contextmanager
def target(folder):
    import django
    from django.conf import settings
    db = Path(folder) / "target.db"
    settings.configure(
        STATIC_URL="/static/", SECRET_KEY="test", ALLOWED_HOSTS=["127.0.0.1"], ROOT_URLCONF=__name__,
        DATABASES={"default": {"ENGINE":"django.db.backends.sqlite3", "NAME":db}},
        INSTALLED_APPS=["django.contrib." + app for app in
                        ("auth","contenttypes","admin","messages","sessions","staticfiles")],
        TEMPLATES=[{"BACKEND":"django.template.backends.django.DjangoTemplates","APP_DIRS":True,
                    "OPTIONS":{"context_processors":["django.template.context_processors.request",
                        "django.contrib.auth.context_processors.auth",
                        "django.contrib.messages.context_processors.messages"]}}],
        MIDDLEWARE=["django.contrib.sessions.middleware.SessionMiddleware",
                    "django.contrib.auth.middleware.AuthenticationMiddleware",
                    "django.contrib.messages.middleware.MessageMiddleware"],
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    django.setup()
    from django.contrib import admin
    from django.contrib.auth.models import User, Group
    from django.core import mail
    from django.core.management import call_command
    from django.core.wsgi import get_wsgi_application
    from django.urls import path
    global urlpatterns
    urlpatterns = [path("", admin.site.urls)]
    call_command("migrate", verbosity=0)
    user = User.objects.create_superuser("tester", password=None)
    from django.test import Client
    client = Client()
    client.force_login(user)
    cookie = client.cookies.output(header="", attrs=[]).strip().split(";")[0]
    from django.contrib.staticfiles.handlers import StaticFilesHandler
    handler = StaticFilesHandler(get_wsgi_application())
    mail.get_connection()
    def signed_in(environ, start):
        environ["HTTP_COOKIE"] = cookie + "; " + environ.get("HTTP_COOKIE", "")
        return handler(environ, start)
    with serve(signed_in, db, lambda: len(mail.outbox)) as app:
        yield app
    assert list(Group.objects.values_list("name", flat=True)) == ["Independent group"]


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        source = demonstrate(folder)
        print(source.steps, flush=True)
        result = transfer_insert(source, target, {"teams.name":"Independent group"},
                                 ignore=("django_admin_log",))
        print(result)
        assert result.report.verdict == "match"
