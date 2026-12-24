import urllib.request
from pathlib import Path

SOURCE = "https://iptv-org.github.io/iptv/countries/tr.m3u"

channels_file = Path("channels.txt")
output_file = Path("playlist.m3u")

# Kanal seçimlerini oku
selected = {}

for line in channels_file.read_text(encoding="utf-8").splitlines():
    line = line.strip()

    if not line or line.startswith("#"):
        continue

    parts = [x.strip() for x in line.split("|")]

    if len(parts) >= 3:
        selected[parts[0]] = {
            "name": parts[1],
            "group": parts[2]
        }

# Kaynak listeyi indir
request = urllib.request.Request(
    SOURCE,
    headers={"User-Agent": "Mozilla/5.0"}
)

with urllib.request.urlopen(request, timeout=30) as response:
    source = response.read().decode("utf-8")

# Kanalları filtrele
result = ["#EXTM3U"]

lines = source.splitlines()

for i, line in enumerate(lines):
    if not line.startswith("#EXTINF:"):
        continue

    stream = lines[i + 1].strip() if i + 1 < len(lines) else ""

    if not stream or stream.startswith("#"):
        continue

    channel_id = None

    for part in line.split():
        if part.startswith("tvg-id="):
            channel_id = part.split("=", 1)[1].strip('"')
            break

    if channel_id not in selected:
        continue

    channel = selected[channel_id]

    import re

    logo_match = re.search(r'tvg-logo="([^"]*)"', line)
    logo = logo_match.group(1) if logo_match else ""

    result.append(
        f'#EXTINF:-1 tvg-id="{channel_id}" '
        f'tvg-logo="{logo}" '
        f'group-title="{channel["group"]}",{channel["name"]}'
    )

    result.append(stream)

output_file.write_text(
    "\n".join(result) + "\n",
    encoding="utf-8"
)

print(f"{len(result) // 2} kanal oluşturuldu.")
