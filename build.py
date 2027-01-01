import re
import urllib.request
import urllib.error
from pathlib import Path
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

CHANNELS_FILE = Path("channels.txt")
SOURCES_FILE = Path("sources.txt")
OUTPUT_FILE = Path("playlist.m3u")
REPORT_FILE = Path("report.txt")

def download(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as response:
        return response.read().decode("utf-8", errors="replace")

def parse_channels():
    channels = {}
    for line in CHANNELS_FILE.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [x.strip() for x in line.split("|", 3)]
        if len(parts) < 3:
            continue
        if parts[0] in channels:
            raise ValueError(f"Tekrarlanan kanal ID: {parts[0]}")
        channels[parts[0]] = {
            "name": parts[1],
            "group": parts[2],
            "override": parts[3] if len(parts) > 3 else "",
        }
    return channels

def parse_source(source):
    result = defaultdict(list)
    epg_urls = []
    lines = source.splitlines()
    if lines and lines[0].startswith("#EXTM3U"):
        m = re.search(r'x-tvg-url="([^"]*)"', lines[0])
        if m:
            epg_urls = [u.strip() for u in m.group(1).split(",") if u.strip()]
    for i, line in enumerate(lines):
        if not line.startswith("#EXTINF:"):
            continue
        match = re.search(r'tvg-id="([^"]*)"', line)
        if not match or not match.group(1):
            continue
        channel_id = match.group(1).strip()
        logo_match = re.search(r'tvg-logo="([^"]*)"', line)
        logo = logo_match.group(1) if logo_match else ""
        headers, stream = [], ""
        for j in range(i + 1, len(lines)):
            candidate = lines[j].strip()
            if candidate.startswith("#EXTVLCOPT:"):
                headers.append(candidate)
            elif candidate.startswith("#EXTINF:"):
                break
            elif candidate and not candidate.startswith("#"):
                stream = candidate
                break
        if stream:
            result[channel_id].append(
                {"logo": logo, "stream": stream, "headers": headers}
            )
    return result, epg_urls

def load_sources():
    sources = []
    for line in SOURCES_FILE.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            sources.append(line)
    # index.m3u her seyi icerir, en sona al ki ozel listeler once gelsin
    sources.sort(key=lambda u: u.rstrip("/").endswith("index.m3u"))
    return sources

def check_stream(entry):
    headers = {"User-Agent": "Mozilla/5.0", "Range": "bytes=0-1023"}
    for h in entry.get("headers", []):
        if h.startswith("#EXTVLCOPT:http-user-agent="):
            headers["User-Agent"] = h.split("=", 1)[1]
        elif h.startswith("#EXTVLCOPT:http-referrer="):
            headers["Referer"] = h.split("=", 1)[1]
    try:
        request = urllib.request.Request(entry["stream"], headers=headers)
        with urllib.request.urlopen(request, timeout=15) as response:
            return f"HTTP {response.status}"
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code}"
    except Exception as e:
        return f"Kontrol edilemedi: {type(e).__name__}"

def find_channel(channel_id, available, lower_map, base_map):
    if channel_id in available:
        return channel_id, available[channel_id], "BIREBIR"
    key = lower_map.get(channel_id.lower())
    if key:
        return key, available[key], "HARF-FARKI"
    keys = base_map.get(channel_id.split("@")[0].lower(), [])
    if keys:
        return keys[0], available[keys[0]], f"FEED-FARKI ({keys[0]})"
    return None, [], "YOK"

def main():
    print("Kanal secimleri okunuyor...")
    selected = parse_channels()
    sources = load_sources()

    available = defaultdict(list)
    epg_urls = []
    source_report = []
    print(f"{len(sources)} kaynak bulundu.")

    for index, source_url in enumerate(sources, 1):
        print(f"Kaynak {index}/{len(sources)} indiriliyor...")
        try:
            parsed, epgs = parse_source(download(source_url))
            for u in epgs:
                if u not in epg_urls:
                    epg_urls.append(u)
            new_count = 0
            for channel_id, entries in parsed.items():
                if channel_id not in available:
                    new_count += 1
                for entry in entries:
                    entry = {**entry, "source": source_url}
                    if entry["stream"] not in [e["stream"] for e in available[channel_id]]:
                        available[channel_id].append(entry)
            source_report.append(
                f"OK | {source_url} | {len(parsed)} kanal | {new_count} yeni"
            )
        except Exception as e:
            source_report.append(f"HATA | {source_url} | {type(e).__name__}: {e}")

    print(f"Toplam {len(available)} farkli kanal bulundu.")

    lower_map = {k.lower(): k for k in available}
    base_map = defaultdict(list)
    for k in available:
        base_map[k.split("@")[0].lower()].append(k)

    header = "#EXTM3U"
    if epg_urls:
        header += f' x-tvg-url="{",".join(epg_urls)}"'
    output = [header]
    rows = []
    categories = Counter()
    missing = []
    backup_count = 0

    for channel_id, channel in selected.items():
        name, group = channel["name"], channel["group"]
        found_id, entries, match_type = find_channel(
            channel_id, available, lower_map, base_map
        )

        # Ana yayin + yedekler, ayni link tekrar kaydedilmez
        playlist_entries = []
        seen = set()
        if channel["override"]:
            playlist_entries.append(
                {"stream": channel["override"], "headers": [], "logo": "", "source": "OZEL"}
            )
            seen.add(channel["override"])
        for e in entries:
            if e["stream"] not in seen:
                seen.add(e["stream"])
                playlist_entries.append(e)

        if not playlist_entries:
            benzer = base_map.get(channel_id.split("@")[0].lower(), [])
            missing.append(
                f"{name} | aranan: {channel_id} | benzer: {', '.join(benzer) or 'yok'}"
            )
            continue

        logo = next((e["logo"] for e in entries if e.get("logo")), "")

        for n, entry in enumerate(playlist_entries):
            label = name if n == 0 else f"{name} (Yedek {n})" if n > 1 else f"{name} (Yedek)"
            output.append(
                f'#EXTINF:-1 tvg-id="{found_id or channel_id}" '
                f'tvg-logo="{logo}" group-title="{group}",{label}'
            )
            output.extend(entry.get("headers", []))
            output.append(entry["stream"])
            if n > 0:
                backup_count += 1

        categories[group] += 1
        main_entry = playlist_entries[0]
        rows.append((name, group, main_entry.get("source", "KAYNAK"),
                     match_type, len(playlist_entries) - 1, main_entry))

    with ThreadPoolExecutor(max_workers=10) as pool:
        statuses = list(pool.map(check_stream, [r[5] for r in rows]))

    report = [
        f"{name} | {group} | {match_type} | yedek: {count} | {source} | {status}"
        for (name, group, source, match_type, count, _), status in zip(rows, statuses)
    ]

    OUTPUT_FILE.write_text("\n".join(output) + "\n", encoding="utf-8")

    summary = [
        "IPTV GUNCELLEME RAPORU",
        "======================",
        f"Secilen kanal: {len(selected)}",
        f"Olusturulan kanal: {sum(categories.values())}",
        f"Yedek yayin: {backup_count}",
        f"Eksik kanal: {len(missing)}",
        f"EPG: {', '.join(epg_urls) or 'yok'}",
        "",
        "KAYNAK RAPORU:",
        *source_report,
        "",
        "KATEGORILER:",
        *[f"{g}: {c}" for g, c in categories.items()],
        "",
        "YAYIN KONTROLLERI:",
        *report,
        "",
        "ESLESMEYEN KANALLAR:",
        *(missing or ["Yok"]),
    ]

    REPORT_FILE.write_text("\n".join(summary), encoding="utf-8")
    print("\n".join(summary))
    print("\nPlaylist olusturuldu!")

if __name__ == "__main__":
    main()
