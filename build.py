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
        channel_id = parts[0]
        if channel_id in channels:
            raise ValueError(f"Tekrarlanan kanal ID: {channel_id}")
        channels[channel_id] = {
            "name": parts[1],
            "group": parts[2],
            "override": parts[3] if len(parts) > 3 else "",
        }
    return channels

def parse_source(source):
    result = defaultdict(list)
    lines = source.splitlines()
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
    return result

def load_sources():
    sources = []
    for line in SOURCES_FILE.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            sources.append(line)
    return sources

def check_stream(url):
    try:
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0", "Range": "bytes=0-1023"},
        )
        with urllib.request.urlopen(request, timeout=15) as response:
            return f"HTTP {response.status}"
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code}"
    except Exception as e:
        return f"Kontrol edilemedi: {type(e).__name__}"

def find_channel(channel_id, available, lower_map, base_map):
    # 1. Birebir
    if channel_id in available:
        return channel_id, available[channel_id], "BIREBIR"
    # 2. Buyuk/kucuk harf duyarsiz
    key = lower_map.get(channel_id.lower())
    if key:
        return key, available[key], "HARF-FARKI"
    # 3. @SD/@HD/@MENA kismi olmadan ana ID
    base = channel_id.split("@")[0].lower()
    keys = base_map.get(base, [])
    if keys:
        return keys[0], available[keys[0]], f"FEED-FARKI ({keys[0]})"
    return None, [], "YOK"

def main():
    print("Kanal secimleri okunuyor...")
    selected = parse_channels()
    sources = load_sources()

    available = defaultdict(list)
    source_report = []
    print(f"{len(sources)} kaynak bulundu.")

    for index, source_url in enumerate(sources, 1):
        print(f"Kaynak {index}/{len(sources)} indiriliyor...")
        try:
            parsed = parse_source(download(source_url))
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

    output = ["#EXTM3U"]
    rows = []
    categories = Counter()
    missing = []

    for channel_id, channel in selected.items():
        name, group = channel["name"], channel["group"]
        found_id, entries, match_type = find_channel(
            channel_id, available, lower_map, base_map
        )
        entry = entries[0] if entries else {}

        if channel["override"]:
            stream, headers, source_type = channel["override"], [], "OZEL"
        else:
            stream = entry.get("stream", "")
            headers = entry.get("headers", [])
            source_type = entry.get("source", "KAYNAK")

        if not stream:
            benzer = base_map.get(channel_id.split("@")[0].lower(), [])
            missing.append(
                f"{name} | aranan: {channel_id} | benzer: {', '.join(benzer) or 'yok'}"
            )
            continue

        logo = entry.get("logo", "")
        if not logo:
            for e in entries:
                if e.get("logo"):
                    logo = e["logo"]
                    break

        output.append(
            f'#EXTINF:-1 tvg-id="{found_id or channel_id}" '
            f'tvg-logo="{logo}" group-title="{group}",{name}'
        )
        output.extend(headers)
        output.append(stream)
        categories[group] += 1
        rows.append((name, group, source_type, match_type, len(entries), stream))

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
        f"Eksik kanal: {len(missing)}",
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
