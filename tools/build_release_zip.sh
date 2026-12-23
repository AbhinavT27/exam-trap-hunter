#!/usr/bin/env bash
# Build download/exam-trap-hunter.zip for the Claude app upload.
# The folder inside must be named exactly "exam-trap-hunter" (= the skill name).
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf dist download/exam-trap-hunter.zip && mkdir -p dist/stage/exam-trap-hunter download
cp -r SKILL.md LICENSE README.md scripts samples references dist/stage/exam-trap-hunter/
find dist/stage -name '__pycache__' -prune -exec rm -rf {} +
(cd dist/stage && zip -qr ../../download/exam-trap-hunter.zip exam-trap-hunter)
rm -rf dist
echo "built download/exam-trap-hunter.zip"
