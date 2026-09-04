"""Unit tests for DATABASE_URL normalisation (config.Settings)."""

from app.config import Settings


def resolve(url: str) -> str:
    """The database URL these settings would actually use."""
    return Settings(DATABASE_URL=url).resolved_database_url()


def test_empty_url_points_at_local_postgres():
    """An empty DATABASE_URL means the local vertibottle database."""
    assert resolve("").startswith("postgresql+pg8000://")
    assert resolve("").endswith("@localhost:5432/vertibottle")


def test_bare_postgres_scheme_gets_a_driver():
    """A bare postgres:// URL gets a driver added."""
    url = resolve("postgres://u:p@db.example.com/vb")
    assert url.startswith("postgresql+")
    assert "u:p@db.example.com/vb" in url


def test_explicit_driver_is_kept():
    """A URL that already names a driver is left alone."""
    url = "postgresql+pg8000://u:p@localhost/vb"
    assert resolve(url) == url


def test_non_postgres_urls_pass_through_untouched():
    """SQLite URLs are left alone."""
    assert resolve("sqlite:///tmp/vb.db") == "sqlite:///tmp/vb.db"
    assert resolve("sqlite://") == "sqlite://"


def test_unrecognised_string_passes_through():
    """Something that is not a URL is passed through for SQLAlchemy to report."""
    assert resolve("not a url") == "not a url"
