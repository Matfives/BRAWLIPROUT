"""L'environnement pytest du site ne dépend pas du bot installé séparément."""

from importlib.util import find_spec

if find_spec("bstracker") is None or find_spec("discord") is None:
    collect_ignore_glob = ["test_*.py"]
