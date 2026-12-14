"""Web browsing and search."""
import math

from api import app, shown


@app.action
def browser(command, context="", **_):
    url = command.parameters.get("url") or command.parameters.get("link") or context
    if url:
        app.show(**shown.page(url))
        app.desktop.open_url(url)
        app.show(**shown.look_up(url))


@app.action
def find(context="", **_):
    import urllib.parse
    import webbrowser

    app.show(detail=context)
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
    url = link["href"] if link else "https://duckduckgo.com/"
    webbrowser.open(url, autoraise=True)
    app.show(**shown.page(url))
    app.show(**shown.look_up(url))


def _video_score(position, video):
    """Popular videos near the top of the results win; a video under three minutes needs ten times the views."""
    score = math.log10((video.get("view_count") or 0) + 1) - position / 10
    return score if (video.get("duration") or 0) >= 180 else score - 1


@app.action
def find_video(context="", **_):
    """Opens the best of the first YouTube results for the request. This search does not return Shorts."""
    import webbrowser
    import yt_dlp

    app.show(detail=context)
    with yt_dlp.YoutubeDL({"extract_flat": True, "quiet": True}) as ydl:
        videos = ydl.extract_info(f"ytsearch20:{context}", download=False)["entries"]
    if videos:
        _, best = max(enumerate(videos), key=lambda result: _video_score(*result))
        webbrowser.open("https://www.youtube.com/watch?v=" + best["id"], autoraise=True)
        app.show(**shown.video(best["id"], best.get("title") or context, best.get("channel") or best.get("uploader") or ""))
    else:
        app.show(done="Found no video")
        app.say(app.locales.translate("web", "video_not_found"))
