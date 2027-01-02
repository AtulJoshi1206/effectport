"""Local admin apps for repeatable development trials. Only synthetic data."""
from contextlib import contextmanager
import secrets
from admin_transfer import serve


@contextmanager
def flask_app(db, password):
    from flask import Flask, redirect, request, session
    from flask_admin import Admin
    from flask_admin.contrib.sqla import ModelView
    from sqlalchemy import Column, Integer, String, create_engine
    from sqlalchemy.orm import declarative_base, scoped_session, sessionmaker

    base = declarative_base()

    class Client(base):
        __tablename__ = "clients"
        id = Column(Integer, primary_key=True)
        name = Column(String, nullable=False)
        email = Column(String, nullable=False)

    class Invoice(base):
        __tablename__ = "invoices"
        id = Column(Integer, primary_key=True)
        number = Column(String)
        status = Column(String)

    app = Flask(__name__)
    app.secret_key = secrets.token_bytes(32)
    engine = create_engine(f"sqlite:///{db}")
    base.metadata.create_all(engine)
    store = scoped_session(sessionmaker(bind=engine))
    admin = Admin(app, url="/")
    for model in (Client, Invoice):
        admin.add_view(ModelView(model, store))

    @app.before_request
    def login():
        if session.get("user"):
            return
        if request.form.get("user") == "tester" and request.form.get("pass") == password:
            session["user"] = "tester"
            return redirect("/")
        return ('<form method="post"><label>Username<input name=user></label>'
                '<label>Password<input type=password name=pass></label><button>Sign in</button></form>')

    @app.teardown_appcontext
    def close(error):
        store.remove()

    with serve(app, db, lambda: 0) as server:
        yield server
    engine.dispose()


@contextmanager
def django_app(db, password):
    import django
    from django.conf import settings
    settings.configure(
        STATIC_URL="/static/", SECRET_KEY=secrets.token_hex(32), ALLOWED_HOSTS=["127.0.0.1"],
        ROOT_URLCONF=__name__, DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": db}},
        INSTALLED_APPS=["django.contrib." + name for name in
                        ("auth", "contenttypes", "admin", "messages", "sessions", "staticfiles")],
        TEMPLATES=[{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True,
                    "OPTIONS": {"context_processors": ["django.template.context_processors.request",
                        "django.contrib.auth.context_processors.auth", "django.contrib.messages.context_processors.messages"]}}],
        MIDDLEWARE=["django.contrib.sessions.middleware.SessionMiddleware",
                    "django.contrib.auth.middleware.AuthenticationMiddleware",
                    "django.contrib.messages.middleware.MessageMiddleware"],
        SESSION_ENGINE="django.contrib.sessions.backends.signed_cookies",
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    django.setup()
    from django.contrib import admin
    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.core.wsgi import get_wsgi_application
    from django.db import connection, models
    from django.urls import path
    from django.contrib.staticfiles.handlers import StaticFilesHandler

    class Client(models.Model):
        name = models.CharField(max_length=100)
        email = models.EmailField()

        class Meta:
            app_label = "auth"
            db_table = "clients"

        def __str__(self):
            return self.name

    class Invoice(models.Model):
        number = models.CharField(max_length=100)
        status = models.CharField(max_length=20)

        class Meta:
            app_label = "auth"
            db_table = "invoices"

        def __str__(self):
            return self.number

    call_command("migrate", verbosity=0)
    with connection.schema_editor() as schema:
        for model in (Client, Invoice):
            schema.create_model(model)
            admin.site.register(model)
    # Avoid charging the first policy for framework metadata created lazily on first access.
    import os
    if os.getenv("WARM_METADATA") == "1":
        from django.contrib.contenttypes.models import ContentType
        ContentType.objects.get_for_models(Client, Invoice)
    User.objects.create_superuser("tester", password=password)
    global urlpatterns
    urlpatterns = [path("", admin.site.urls)]
    with serve(StaticFilesHandler(get_wsgi_application()), db, lambda: 0) as server:
        yield server
    connection.close()
