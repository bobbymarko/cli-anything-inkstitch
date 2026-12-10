set -u
D=$(mktemp -d -p ${TMPDIR:-/tmp})
cat > $D/d.svg <<'S'
<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" width="40mm" height="40mm" viewBox="0 0 40 40">
 <path id="f" d="M5,5 L35,5 L35,35 L5,35 Z" fill="#ff0000" inkstitch:fill_method="tatami_fill"/>
 <path id="x" d="M5,5 L35,5 L35,35 L5,35 Z" fill="#00ff00" inkstitch:fill_method="cross_stitch"/>
 <path id="z" d="M5,5 L35,35" fill="none" stroke="#000" stroke-width="0.3" inkstitch:stroke_method="zigzag_stitch"/>
 <path id="h" d="M5,5 L35,5 L35,35 L5,35 Z" fill="#0000ff" inkstitch:fill_method="tatami_fill" inkstitch:row_spacing_mm="-1" inkstitch:pull_compensation_mm="-0.5"/>
</svg>
S
P=$D/d.inkstitch-cli.json
C="python -m cli_anything_inkstitch --json"
$C document open --project $P --svg $D/d.svg >/dev/null
for a in "f --row-spacing-mm -1" "f --row-spacing-mm 0.05" "f --pull-compensation-mm -0.5" "f --row-spacing-mm 6" "x --fill-coverage 50" "z --zigzag-angle 120"; do
  set -- $a; out=$($C params set --project $P --id $1 $2 $3 2>&1); echo "params set --id $1 $2 $3 -> exit $? : $(echo "$out" | tr '\n' ' ' | cut -c1-230)"
done
echo "validate static (element h has row_spacing -1, pull_comp -0.5):"
$C validate static --project $P | python -c "import json,sys; d=json.load(sys.stdin); [print('  ',i['severity'],i['id'],i.get('type'),i['message'][:150]) for i in d['issues'] if i['id'] in ('h',)]; print('   ok =',d['ok'])"
