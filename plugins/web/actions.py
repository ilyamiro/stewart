"""Web browsing and search."""
import re

from api import app


@app.action
def browser(command, context="", **_):
    url = command.parameters.get("url") or command.parameters.get("link") or context
    if url:
        app.desktop.open_url(url)


@app.action
def find(context="", **_):
    import urllib.parse
    import webbrowser

    app.say(app.locales.translate("web", "find", query=context))

    query = urllib.parse.quote(context)
    if any(word in context for word in ("youtube", "ютуб")):
        webbrowser.open("https://www.youtube.com/results?search_query=" + query, autoraise=True)
    else:
        webbrowser.open("https://www.google.com/search?q=" + query, autoraise=True)


@app.action
def find_open(context="", **_):
    """Opens the first DuckDuckGo result for the request."""
    import requests
    import webbrowser
    from bs4 import BeautifulSoup

    response = requests.post(
        "https://html.duckduckgo.com/html/",
        data={"q": context},
        headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                               "Chrome/120.0 Safari/537.36"},
        timeout=10,
    )
    link = BeautifulSoup(response.text, "lxml").select_one(".result__a")
    webbrowser.open(link["href"] if link else "https://duckduckgo.com/", autoraise=True)


@app.action
def find_video(context="", **_):
    import urllib.parse
    import urllib.request
    import webbrowser

    html = urllib.request.urlopen(f"https://www.youtube.com/results?search_query={urllib.parse.quote(context)}")
    video_ids = re.findall(r"watch\?v=(\S{11})", html.read().decode())
    if video_ids:
        webbrowser.open("https://www.youtube.com/watch?v=" + video_ids[0], autoraise=True)
    else:
        app.say(app.locales.translate("web", "video_not_found"))
