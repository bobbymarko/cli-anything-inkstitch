set -u
d=$(mktemp -d); export XDG_CACHE_HOME=$d/c XDG_CONFIG_HOME=$d/cfg
cat > $d/d.svg <<'X'
<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" width="40mm" height="40mm" viewBox="0 0 40 40"><path id="e" d="M5,5 L35,5 L35,35 L5,35 Z" fill="#ff0000" inkstitch:fill_method="auto_fill"/></svg>
X
python -m cli_anything_inkstitch --json document open --project $d/p.json --svg $d/d.svg >/dev/null
python -m cli_anything_inkstitch params set --project $d/p.json --id e --row-spacing-mm 0.05; echo "exit=$?"
grep -o 'row_spacing_mm="[^"]*"' $d/d.svg || echo "(not written)"
