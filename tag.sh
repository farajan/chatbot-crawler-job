#!/bin/bash
set -e

git fetch --tags --quiet

LATEST_TAG=$(git tag --list 'v[0-9]*.[0-9]*.[0-9]*' --sort=-v:refname | head -n 1)

if [ -z "$LATEST_TAG" ]; then
  NEW_VERSION="0.0.1"
else
  VERSION=${LATEST_TAG#v}
  IFS='.' read -r MAJOR MINOR PATCH <<< "$VERSION"
  PATCH=$((PATCH + 1))
  NEW_VERSION="${MAJOR}.${MINOR}.${PATCH}"
fi

NEW_TAG="v${NEW_VERSION}"

echo "Latest tag: ${LATEST_TAG:-<none>}"
echo "New tag:    ${NEW_TAG}"

git tag -a "${NEW_TAG}" -m "Release ${NEW_TAG}"
git push origin "${NEW_TAG}"

echo "Tag ${NEW_TAG} created and pushed."
