"""
The assistant's shared services, which plugins reach as `from api import app`. The app is built when it is first asked
for, not when a module of this package (api.commands, api.shown) is imported: those are also used without it.
"""


def __getattr__(name):
    if name != "app":
        raise AttributeError(f"module 'api' has no attribute '{name}'")
    from .app import AppAPI  # which makes `app` the module api/app.py until it is replaced here
    global app
    app = AppAPI()
    return app


__all__ = ["app"]
