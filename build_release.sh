#!/usr/bin/env bash
# Builds the two release downloads into build_release/:
#   MapleTracker.exe  - single file (also copied over ./MapleTracker.exe)
#   MapleTracker.zip  - unpacked build (exe + _internal) with the assets, boss and sources folders
#   BossTracker.exe / BossTracker.zip - the same under the old name. Upload them with every release: installs from before the new
#   name (up to v1.47) only look for these two, and without them they can't update.
# Usage: PY=path/to/python ./build_release.sh
set -e
cd "$(dirname "$0")"
PY=${PY:-python}
OUT=build_release
rm -rf "$OUT"
common=(--noconsole --noupx --name MapleTracker --icon="$PWD/icon.ico" --workpath "$OUT/work" --specpath "$OUT" -y main.py)

"$PY" -m PyInstaller --onefile --distpath "$OUT/onefile" "${common[@]}"
"$PY" -m PyInstaller --onedir --distpath "$OUT/onedir" "${common[@]}"

# Only git-tracked images go in the zip (and all buff pictures, also before they are committed), never boss_tracker_data.json or local extras.
{ git ls-files assets boss sources; ls assets/buffs/*.png; } | sort -u | while read -r f; do
    mkdir -p "$OUT/onedir/MapleTracker/$(dirname "$f")"
    cp "$f" "$OUT/onedir/MapleTracker/$f"
done

cp "$OUT/onefile/MapleTracker.exe" "$OUT/MapleTracker.exe"
cp "$OUT/MapleTracker.exe" "$OUT/BossTracker.exe"
for n in MapleTracker BossTracker; do
    cp "$OUT/MapleTracker.exe" $n.exe || echo "WARNING: ./$n.exe is open - close the app and copy it from $OUT"
done
(cd "$OUT/onedir" && "$PY" -m zipfile -c ../MapleTracker.zip MapleTracker/)
mv "$OUT/onedir/MapleTracker" "$OUT/onedir/BossTracker"
mv "$OUT/onedir/BossTracker/MapleTracker.exe" "$OUT/onedir/BossTracker/BossTracker.exe"
(cd "$OUT/onedir" && "$PY" -m zipfile -c ../BossTracker.zip BossTracker/)
ls -la "$OUT"/*.exe "$OUT"/*.zip
