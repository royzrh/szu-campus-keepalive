#!/usr/bin/env bash
set -euo pipefail

current_sha="$(gh api "repos/${GH_REPO}/git/ref/heads/${GITHUB_REF_NAME}" --jq .object.sha)"
if [ "$current_sha" != "$GITHUB_SHA" ]; then
    echo 'A newer commit is on the branch; keeping its downloads.'
    exit 0
fi

work="$(mktemp -d -t campus-publish.XXXXXXXX)"
trap 'rm -r -- "$work"' EXIT

# Upload one package to the release of this version; notes.md is prepared below.
publish() {
    local tag="$1" title="$2" asset="$3"
    local name checksum staged release_id staged_id old_id verified_sha final_id
    name="$(basename "$asset")"
    checksum="$(sha256sum "$asset" | cut -d ' ' -f 1)"
    staged="${name}.pending-${GITHUB_SHA}"

    if ! release_id="$(gh release view "$tag" --json databaseId --jq .databaseId)"; then
        gh release create "$tag" --target "$GITHUB_SHA" --title "$title" --notes-file "$work/notes.md" --draft
        release_id="$(gh release view "$tag" --json databaseId --jq .databaseId)"
    fi

    # Upload and verify first; the existing download stays available on failure.
    cp -- "$asset" "$work/$staged"
    gh release upload "$tag" "$work/$staged" --clobber
    mkdir -p "$work/verified"
    gh release download "$tag" --pattern "$staged" --dir "$work/verified" --clobber
    verified_sha="$(sha256sum "$work/verified/$staged" | cut -d ' ' -f 1)"
    [ "$verified_sha" = "$checksum" ] || { echo 'Uploaded checksum does not match.' >&2; return 1; }
    staged_id="$(gh api "repos/${GH_REPO}/releases/${release_id}/assets" --jq ".[] | select(.name == \"${staged}\") | .id")"
    [ -n "$staged_id" ]
    old_id="$(gh api "repos/${GH_REPO}/releases/${release_id}/assets" --jq ".[] | select(.name == \"${name}\") | .id")"
    if [ -n "$old_id" ]; then
        gh api --method PATCH "repos/${GH_REPO}/releases/assets/${old_id}" -f name="${name}.previous-${old_id}" >/dev/null
    fi
    gh api --method PATCH "repos/${GH_REPO}/releases/assets/${staged_id}" -f name="$name" >/dev/null

    # Draft releases may exist before GitHub creates their tag.
    if gh api "repos/${GH_REPO}/git/ref/tags/${tag}" >/dev/null 2>&1; then
        gh api --method PATCH "repos/${GH_REPO}/git/refs/tags/${tag}" -f sha="$GITHUB_SHA" -F force=true >/dev/null
    else
        gh api --method POST "repos/${GH_REPO}/git/refs" -f ref="refs/tags/${tag}" -f sha="$GITHUB_SHA" >/dev/null
    fi
    gh release edit "$tag" --title "$title" --notes-file "$work/notes.md" --draft=false --latest=false
    verified_sha="$(gh api "repos/${GH_REPO}/git/ref/tags/${tag}" --jq .object.sha)"
    [ "$verified_sha" = "$GITHUB_SHA" ]
    final_id="$(gh api "repos/${GH_REPO}/releases/${release_id}/assets" --jq ".[] | select(.name == \"${name}\") | .id")"
    [ "$final_id" = "$staged_id" ]

    # Remove only earlier downloads renamed by this script, after publication.
    while IFS=$'\t' read -r previous_id previous_name; do
        case "$previous_name" in
            "$name".previous-*) gh api --method DELETE "repos/${GH_REPO}/releases/assets/${previous_id}" ;;
        esac
    done < <(gh api "repos/${GH_REPO}/releases/${release_id}/assets" --jq '.[] | [.id, .name] | @tsv')
}

if [ "$GITHUB_REF_NAME" != main ]; then
    echo 'Only main publishes downloads.' >&2
    exit 1
fi

# The single source of the version number is common/campus_core.py.
version="${CAMPUS_VERSION:-$(sed -n "s/^__version__ = '\(.*\)'/\1/p" common/campus_core.py)}"
[ -n "$version" ] || { echo 'Version number not found.' >&2; exit 1; }
tag="v${version}"
shopt -s nullglob
# Only installers are published: Windows setup, macOS disk image, Debian package.
assets=(dist/szu-campus-keepalive-"${version}"-*-setup.exe dist/szu-campus-keepalive-"${version}"-*.dmg dist/szu-campus-keepalive-"${version}"-*.deb)
[ "${#assets[@]}" -gt 0 ] || { echo "No packages for ${version} in dist." >&2; exit 1; }

platform_name() {
    case "$1" in
        *-windows-gallery-setup.exe) echo 'Windows 图片轮换版' ;;
        *-windows-setup.exe) echo 'Windows' ;;
        *-macos.dmg) echo 'macOS 13+' ;;
        *-linux.deb) echo 'Linux（Debian / Ubuntu）' ;;
        *) echo '其他' ;;
    esac
}
{
    printf '深圳大学校园网保活 %s\n\n' "$tag"
    printf '| 平台 | 文件 | SHA256 |\n| --- | --- | --- |\n'
    for asset in "${assets[@]}"; do
        printf '| %s | %s | `%s` |\n' "$(platform_name "$asset")" "$(basename "$asset")" \
            "$(sha256sum "$asset" | cut -d ' ' -f 1)"
    done
    printf '\n安装和使用方法见 [README](https://github.com/%s#readme)，更新内容见 [CHANGELOG](https://github.com/%s/blob/main/CHANGELOG.md)。\n\n源码提交：%s\n' \
        "$GH_REPO" "$GH_REPO" "$GITHUB_SHA"
} > "$work/notes.md"

for asset in "${assets[@]}"; do
    publish "$tag" "$tag" "$asset"
done
gh release edit "$tag" --latest
