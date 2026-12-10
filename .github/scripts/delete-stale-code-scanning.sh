#!/usr/bin/env bash
# Removes code scanning configurations that no workflow uploads any more, so that pull requests
# stop ending in the neutral "1 configuration not found" CodeQL and Trivy checks.
#
# GitHub compares a pull request with the default branch configuration by configuration. When a
# workflow, job or category is renamed, the analysis from the old name stays on the default
# branch for ever, and every pull request warns that it cannot find it. Only deleting those
# analyses clears the warning. That cannot be undone, so nothing is deleted unless --delete is
# given, and only for the categories named.
#
# It needs a token that may read and delete code scanning analyses (a repository admin's
# `gh auth login`, not the one a workflow gets for a pull request).
#
# Usage: delete-stale-code-scanning.sh [--delete] [--repo owner/name] [--branch name] [category...]
#   no category   lists every configuration on the branch, with when it was last uploaded
#   category...   names the configurations to remove (as the list shows them); without --delete
#                 it only says what would go
set -euo pipefail

repo="$(gh repo view --json nameWithOwner --jq .nameWithOwner)"
branch="$(gh repo view --json defaultBranchRef --jq .defaultBranchRef.name)"
delete=false
categories=()
while (($#)); do
  case "$1" in
    --delete) delete=true ;;
    --repo) repo="${2:?--repo needs owner/name}"; shift ;;
    --branch) branch="${2:?--branch needs a name}"; shift ;;
    -*) echo "Unknown option: $1" >&2; exit 2 ;;
    *) categories+=("$1") ;;
  esac
  shift
done

analyses="$(gh api --paginate "repos/$repo/code-scanning/analyses?ref=refs/heads/$branch&per_page=100" |
  jq -s 'add // []')"

if ((${#categories[@]} == 0)); then
  echo "Configurations on $branch (newest upload first):"
  jq -r '
    group_by(.category) | map(max_by(.created_at)) | sort_by(.created_at) | reverse[] |
    "  \(.category)\t\(.tool.name)\tlast uploaded \(.created_at) for \(.commit_sha[0:7])"
  ' <<<"$analyses"
  echo "Name the ones to remove: those the workflows no longer upload, and so are not recent."
  exit 0
fi

for category in "${categories[@]}"; do
  # Newest first: GitHub only deletes the latest analysis of a configuration at a time.
  ids="$(jq -r --arg category "$category" \
    '[.[] | select(.category == $category)] | sort_by(.created_at) | reverse | .[].id' <<<"$analyses")"
  if [[ -z "$ids" ]]; then
    echo "No analysis with the category '$category' on $branch."
    continue
  fi
  count="$(wc -l <<<"$ids")"
  if [[ "$delete" != true ]]; then
    echo "Would delete $count analyses of '$category' on $branch. Run again with --delete."
    continue
  fi
  url="repos/$repo/code-scanning/analyses/$(head -n 1 <<<"$ids")"
  # The last analysis of a configuration is only deleted when the call says it is meant.
  if ((count == 1)); then url+="?confirm_delete"; fi
  while [[ -n "$url" ]]; do
    reply="$(gh api --method DELETE "$url")"
    # The reply points at the next analysis to delete, and says when it is the last one.
    url="$(jq -r '.confirm_delete_url // .next_analysis_url // empty' <<<"$reply")"
  done
  echo "Deleted the $count analyses of '$category' on $branch."
done
