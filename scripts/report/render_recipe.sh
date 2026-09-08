#!/usr/bin/env bash
set -euo pipefail

PROJECT_PATH="/Users/philippwalter/AndroidStudioProjects/Recitree"

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
cat > "$tmp"

echo "$(jq '. += {"id": "1"}' ${tmp})" > ${tmp}

INPUT_HASH=$(shasum -a 256 "$tmp" | awk '{print $1}')

(
  cd "${PROJECT_PATH}"
  ./gradlew :app:testDebugUnitTest \
    --tests "com.zuramm.recitree.StepGraphSnapshotTest" \
    -PrecipePath="${tmp}"
) >&2

OUTPUT_IMAGE_PATH="${PROJECT_PATH}/app/build/reports/paparazzi/debug/images/${INPUT_HASH}.png"
B64=$(base64 < "${OUTPUT_IMAGE_PATH}" | tr -d '\n')
printf '<img src="data:image/png;base64,%s" alt="recipe" />\n' "$B64"

rm -f "$OUTPUT_IMAGE_PATH"
