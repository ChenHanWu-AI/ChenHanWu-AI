"""Build both cards in a separate staging directory. No third-party dependencies."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

OWNER = "ChenHanWu-AI"


def api(route):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "ChenHanWu-AI-profile"}
    token = os.getenv("PROFILE_GITHUB_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    request = Request("https://api.github.com/" + route, headers=headers)
    for attempt in range(3):
        try:
            with urlopen(request, timeout=20) as response:
                return json.load(response)
        except HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
            delay = int(error.headers.get("Retry-After", 60 if error.code == 429 else 2**attempt))
            if not 0 <= delay <= 60:
                raise
        except (TimeoutError, URLError):
            if attempt == 2:
                raise
            delay = 2**attempt
        time.sleep(delay)


def collect(fetch):
    repos = []
    seen = set()
    for page in range(1, 101):
        rows = fetch(f"users/{OWNER}/repos?per_page=100&page={page}")
        if not isinstance(rows, list):
            raise ValueError("Invalid repository listing")
        for r in rows:
            if r["private"] is not False or r["fork"] is not False:
                continue
            name = r["name"]
            if name.lower() == OWNER.lower():
                continue
            if r["full_name"].lower() != f"{OWNER}/{name}".lower() or name.lower() in seen:
                raise ValueError("Unexpected owner or duplicate repository")
            seen.add(name.lower())
            for field in ("stargazers_count", "forks_count"):
                if type(r[field]) is not int or r[field] < 0:
                    raise ValueError("Invalid repository counters")
            repos.append(r)
        if len(rows) < 100:
            break
    else:
        raise ValueError("Pagination incomplete")

    languages = Counter()
    for r in repos:
        row = fetch(f"repos/{OWNER}/{quote(r['name'], safe='')}/languages")
        if not isinstance(row, dict) or (not row and r["language"] is not None):
            raise ValueError("Missing language data for " + r["name"])
        if any(not k or type(v) is not int or v <= 0 for k, v in row.items()):
            raise ValueError("Invalid language data")
        languages.update(row)
    if not repos or not languages:
        raise ValueError("Empty data. Keeping previous cards.")
    return repos, languages


def label(x,y,text,size=13,color="#e5e9ff",weight=500):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}">{escape(str(text))}</text>'


def card(title,body,foot):
    svg='<svg xmlns="http://www.w3.org/2000/svg" width="390" height="189" viewBox="0 -4 390 189"><rect width="390" height="181" rx="13" fill="#191933"/><g font-family="Segoe UI,Arial,sans-serif">'
    svg+=label(20,31,title,18,"#c7adff",700)+body+label(20,164,foot,11,"#a7accd")+'</g></svg>'
    return svg.encode("utf-8")


def render(repos, languages):
    counts=[len(repos),sum(r["stargazers_count"] for r in repos),sum(r["forks_count"] for r in repos),len(languages)]
    icons=['M2 2h12v12H2V2M2 10h12M5 5h5','M8 1l2 4.5 5 .5-4 3.5 1.5 5L8 12l-4.5 2.5L5 9.5 1 6l5-.5Z','M3 4v2q0 2 5 2t5-2V4M8 8v4M1 3a2 2 0 1 0 4 0a2 2 0 1 0-4 0M11 3a2 2 0 1 0 4 0a2 2 0 1 0-4 0M6 14a2 2 0 1 0 4 0a2 2 0 1 0-4 0','M5 4L1 8l4 4m6-8 4 4-4 4M10 1L6 15']
    s=''
    for i,(k,v,c) in enumerate(zip(['Projects','Stars','Forks','Languages'],counts,['#55d9fc','#ffcf56','#ff82ad','#8af5b7'])):
        x=21+182*(i%2)
        y=68+49*(i//2)
        s+=f'<path transform="translate({x} {y-13})" d="{icons[i]}" fill="none" stroke="{c}" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/>'+label(x+24,y,k,14)+label(x+119,y+2,v,21,c,700)
    stats = card("GitHub Stats",s,"ChenHanWu-AI  /  Public repositories, excluding forks")
    total=sum(languages.values())
    groups=languages.most_common(5)
    groups.append(("Other",total-sum(n for _,n in groups)))
    s='<clipPath id="bar"><rect x="20" y="48" width="350" height="10" rx="5"/></clipPath>'
    offset=20
    for i,((lang,n),c) in enumerate(zip(groups,['#f7df4e','#58a6ff','#c48dfd','#ff77a3','#ffa54a','#59ddc6'])):
        w=350*n/total
        x=24+181*(i%2)
        y=83+24*(i//2)
        s+=f'<rect x="{offset}" y="48" width="{w}" height="10" clip-path="url(#bar)" fill="{c}"/><circle cx="{x}" cy="{y-4}" r="5" fill="{c}"/>'+label(x+11,y,lang)+label(x+105,y,f"{100*n/total:.1f}%",13,c,600)
        offset+=w
    langs = card("Most Used Languages",s,"By code bytes  /  Public repositories, excluding forks")
    return {"stats.svg": stats, "languages.svg": langs}


def build(output, fetch=api):
    if output.exists():
        raise FileExistsError("Choose a new staging directory. Existing cards are never overwritten.")
    repos, languages = collect(fetch)
    cards = render(repos, languages)
    if set(cards) != {"stats.svg", "languages.svg"}:
        raise ValueError("Incomplete card pair")
    for data in cards.values():
        svg = ET.fromstring(data)
        if svg.tag != "{http://www.w3.org/2000/svg}svg" or svg.get("viewBox") != "0 -4 390 189":
            raise ValueError("Invalid SVG")
    output.mkdir(parents=True)
    for name, data in cards.items():
        (output / name).write_bytes(data)
    print(f"Projects: {len(repos)}, stars: {sum(r['stargazers_count'] for r in repos)}, "
          f"forks: {sum(r['forks_count'] for r in repos)}, languages: {len(languages)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New directory for the two preview files")
    build(parser.parse_args().output)
