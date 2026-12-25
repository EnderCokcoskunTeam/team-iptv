```python
import re
import urllib.request
import urllib.error
from pathlib import Path
from collections import Counter

CHANNELS_FILE = Path("channels.txt")
SOURCES_FILE = Path("sources.txt")
OUTPUT_FILE = Path("playlist.m3u")
REPORT_FILE = Path("report.txt")


def download(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )

    with urllib.request.urlopen(req, timeout=60) as response:
        return response.read().decode("utf-8")


def parse_channels():
    channels = {}

    for line in CHANNELS_FILE.read_text(
        encoding="utf-8"
    ).splitlines():

        line = line.strip()

        if not line or line.startswith("#"):
            continue

        parts = [x.strip() for x in line.split("|", 3)]

        if len(parts) < 3:
            continue

        channel_id = parts[0]

        if channel_id in channels:
            raise ValueError(
                f"Tekrarlanan kanal ID: {channel_id}"
            )

        channels[channel_id] = {
            "name": parts[1],
            "group": parts[2],
            "override": parts[3] if len(parts) > 3 else ""
        }

    return channels


def parse_source(source):
    result = {}
    lines = source.splitlines()

    for i, line in enumerate(lines):

        if not line.startswith("#EXTINF:"):
            continue

        match = re.search(
            r'tvg-id="([^"]*)"',
            line
        )

        if not match:
            continue

        channel_id = match.group(1)

        logo_match = re.search(
            r'tvg-logo="([^"]*)"',
            line
        )

        logo = logo_match.group(1) if logo_match else ""

        stream = ""

        for j in range(i + 1, len(lines)):
            candidate = lines[j].strip()

            if candidate and not candidate.startswith("#"):
                stream = candidate
                break

        if stream:
            result.setdefault(channel_id, {
                "logo": logo,
                "stream": stream
            })

    return result


def load_sources():
    sources = []

    for line in SOURCES_FILE.read_text(
        encoding="utf-8"
    ).splitlines():

        line = line.strip()

        if line and not line.startswith("#"):
            sources.append(line)

    return sources


def check_stream(url):

    try:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Range": "bytes=0-1023"
            }
        )

        with urllib.request.urlopen(
            request,
            timeout=15
        ) as response:

            return f"HTTP {response.status}"

    except urllib.error.HTTPError as e:
        return f"HTTP {e.code}"

    except Exception as e:
        return f"Kontrol edilemedi: {type(e).__name__}"


def main():

    print("Kanal seçimleri okunuyor...")

    selected = parse_channels()
    sources = load_sources()

    available = {}
    source_report = []

    print(f"{len(sources)} kaynak bulundu.")

    # Bütün kaynakları sırayla tara
    for index, source_url in enumerate(sources, 1):

        print(f"Kaynak {index}/{len(sources)} indiriliyor...")

        try:
            source_data = download(source_url)
            parsed = parse_source(source_data)

            new_count = 0

            for channel_id, data in parsed.items():

                if channel_id not in available:
                    available[channel_id] = {
                        **data,
                        "source": source_url
                    }
                    new_count += 1

                else:
                    # İlk kaynağın yayın adresini koru.
                    # Ancak logo eksikse sonraki kaynaktan tamamla.
                    if not available[channel_id]["logo"] and data["logo"]:
                        available[channel_id]["logo"] = data["logo"]

            source_report.append(
                f"OK | {source_url} | {len(parsed)} kanal | {new_count} yeni"
            )

        except Exception as e:

            source_report.append(
                f"HATA | {source_url} | {type(e).__name__}: {e}"
            )

    print(f"Toplam {len(available)} farklı kanal bulundu.")

    output = ["#EXTM3U"]
    report = []
    categories = Counter()
    missing = []

    for channel_id, channel in selected.items():

        source_channel = available.get(channel_id, {})

        name = channel["name"]
        group = channel["group"]

        # Özel bağlantı her zaman önceliklidir.
        if channel["override"]:
            stream = channel["override"]
            source_type = "OZEL"
        else:
            stream = source_channel.get("stream", "")
            source_type = source_channel.get("source", "KAYNAK")

        if not stream:
            missing.append(name)
            continue

        logo = source_channel.get("logo", "")

        output.append(
            f'#EXTINF:-1 '
            f'tvg-id="{channel_id}" '
            f'tvg-logo="{logo}" '
            f'group-title="{group}",{name}'
        )

        output.append(stream)

        categories[group] += 1

        status = check_stream(stream)

        report.append(
            f"{name} | {group} | {source_type} | {status}"
        )

    OUTPUT_FILE.write_text(
        "\n".join(output) + "\n",
        encoding="utf-8"
    )

    summary = [
        "IPTV GUNCELLEME RAPORU",
        "======================",
        f"Secilen kanal: {len(selected)}",
        f"Olusturulan kanal: {sum(categories.values())}",
        f"Eksik kanal: {len(missing)}",
        "",
        "KAYNAK RAPORU:"
    ]

    summary.extend(source_report)

    summary += [
        "",
        "KATEGORILER:"
    ]

    for group, count in categories.items():
        summary.append(f"{group}: {count}")

    summary += [
        "",
        "YAYIN KONTROLLERI:",
        *report,
        "",
        "ESLESMEYEN KANALLAR:"
    ]

    summary.extend(missing or ["Yok"])

    REPORT_FILE.write_text(
        "\n".join(summary),
        encoding="utf-8"
    )

    print("\n".join(summary))
    print("\nPlaylist olusturuldu!")


if __name__ == "__main__":
    main()
```
