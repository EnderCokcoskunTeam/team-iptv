import re
import urllib.request
import urllib.error
from pathlib import Path
from collections import Counter

SOURCE = "https://iptv-org.github.io/iptv/countries/tr.m3u"

CHANNELS_FILE = Path("channels.txt")
OUTPUT_FILE = Path("playlist.m3u")
REPORT_FILE = Path("report.txt")


def download(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )

    with urllib.request.urlopen(req, timeout=40) as response:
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
            result[channel_id] = {
                "logo": logo,
                "stream": stream
            }

    return result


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

    print("Kaynak liste indiriliyor...")

    source = download(SOURCE)

    print("Kanallar okunuyor...")

    selected = parse_channels()
    available = parse_source(source)

    output = ["#EXTM3U"]
    report = []

    categories = Counter()

    missing = []
    duplicate_count = 0

    for channel_id, channel in selected.items():

        source_channel = available.get(channel_id, {})

        name = channel["name"]
        group = channel["group"]

        # Özel bağlantı varsa her zaman onu kullan
        if channel["override"]:
            stream = channel["override"]
            source_type = "ÖZEL"
        else:
            stream = source_channel.get("stream", "")
            source_type = "KAYNAK"

        if not stream:
            missing.append(name)
            continue

        logo = source_channel.get("logo", "")

        entry = (
            f'#EXTINF:-1 '
            f'tvg-id="{channel_id}" '
            f'tvg-logo="{logo}" '
            f'group-title="{group}",{name}'
        )

        output.append(entry)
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
        "IPTV GÜNCELLEME RAPORU",
        "======================",
        f"Seçilen kanal: {len(selected)}",
        f"Oluşturulan kanal: {sum(categories.values())}",
        f"Eksik kanal: {len(missing)}",
        "",
        "KATEGORİLER:"
    ]

    for group, count in categories.items():
        summary.append(f"{group}: {count}")

    summary += [
        "",
        "YAYIN KONTROLLERİ:",
        *report,
        "",
        "EŞLEŞMEYEN KANALLAR:"
    ]

    summary.extend(missing or ["Yok"])

    REPORT_FILE.write_text(
        "\n".join(summary),
        encoding="utf-8"
    )

    print("\n".join(summary))

    print("\nPlaylist oluşturuldu!")


if __name__ == "__main__":
    main()
