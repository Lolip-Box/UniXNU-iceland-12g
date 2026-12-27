#!/usr/bin/env python3
"""Publish this device repository to GitHub with the Git Data API (no git needed) and
optionally dispatch the iceland 12GB+256GB macOS lab workflow.

Environment:
  GITHUB_TOKEN   personal access token with repo + workflow scopes
  GITHUB_OWNER   account (user or org) that owns the repository
  GITHUB_REPO    repository name (default: UniXNU-iceland-12g)

Usage:
  python publish_and_build.py --repo UniXNU-iceland-12g [--private] [--dispatch]
  python publish_and_build.py --dispatch-only
"""
import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = 'https://api.github.com'
SKIP_DIRS = {'.git', '__pycache__', 'out'}
SKIP_FILES = {'.DS_Store'}


def call(method, path, token, data=None, ok=(200, 201, 204, 404, 422)):
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(API + path, data=body, method=method)
    req.add_header('Authorization', 'Bearer ' + token)
    req.add_header('Accept', 'application/vnd.github+json')
    req.add_header('X-GitHub-Api-Version', '2022-11-28')
    req.add_header('User-Agent', 'iceland-12g-publisher')
    if body is not None:
        req.add_header('Content-Type', 'application/json')
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as err:
        raw = err.read()
        payload = None
        try:
            payload = json.loads(raw)
        except Exception:
            payload = raw.decode(errors='replace')
        return err.code, payload


def fail(message, payload=None):
    print('ERROR:', message, file=sys.stderr)
    if payload is not None:
        print(json.dumps(payload, ensure_ascii=False, indent=2)[:2000], file=sys.stderr)
    raise SystemExit(1)


def repo_exists(owner, repo, token):
    status, data = call('GET', f'/repos/{owner}/{repo}', token)
    if status == 200:
        return data
    if status == 404:
        return None
    fail(f'GET /repos/{owner}/{repo} -> {status}', data)


def ensure_repo(owner, repo, token, private, description):
    existing = repo_exists(owner, repo, token)
    if existing:
        print(f'repository exists: {existing["html_url"]}')
        return existing
    status, data = call('GET', f'/users/{owner}', token)
    kind = 'orgs' if status == 200 and data.get('type') == 'Organization' else 'user'
    payload = {'name': repo, 'private': private, 'description': description, 'auto_init': False}
    if kind == 'orgs':
        status, data = call('POST', f'/orgs/{owner}/repos', token, payload)
    else:
        status, data = call('POST', '/user/repos', token, payload)
    if status not in (200, 201):
        fail(f'create repository -> {status}', data)
    print('repository created:', data['html_url'])
    return data


def collect_files(root):
    for path in sorted(root.rglob('*')):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts) or path.name in SKIP_FILES:
            continue
        yield rel, path


def get_ref(owner, repo, branch, token):
    status, data = call('GET', f'/repos/{owner}/{repo}/git/ref/heads/{branch}', token)
    return data['object']['sha'] if status == 200 else None


def publish(root, owner, repo, branch, token, message):
    parent = get_ref(owner, repo, branch, token)
    tree = []
    for rel, path in collect_files(root):
        content = base64.b64encode(path.read_bytes()).decode()
        status, blob = call('POST', f'/repos/{owner}/{repo}/git/blobs', token,
                            {'content': content, 'encoding': 'base64'})
        if status != 201:
            fail(f'create blob {rel} -> {status}', blob)
        tree.append({'path': rel.as_posix(),
                     'mode': '100755' if (path.suffix == '.sh' or path.name == 'unixnu') else '100644',
                     'type': 'blob', 'sha': blob['sha']})
        print(f'  blob {rel} ({path.stat().st_size} B)')
    payload = {'tree': tree}
    if parent:
        payload['base_tree'] = call('GET', f'/repos/{owner}/{repo}/git/commits/{parent}', token)[1]['tree']['sha']
    status, new_tree = call('POST', f'/repos/{owner}/{repo}/git/trees', token, payload)
    if status != 201:
        fail(f'create tree -> {status}', new_tree)
    status, commit = call('POST', f'/repos/{owner}/{repo}/git/commits', token,
                          {'message': message, 'tree': new_tree['sha'], 'parents': [parent] if parent else []})
    if status != 201:
        fail(f'create commit -> {status}', commit)
    if parent:
        status, data = call('PATCH', f'/repos/{owner}/{repo}/git/refs/heads/{branch}', token,
                            {'sha': commit['sha'], 'force': True})
    else:
        status, data = call('POST', f'/repos/{owner}/{repo}/git/refs', token,
                            {'ref': f'refs/heads/{branch}', 'sha': commit['sha']})
    if status not in (200, 201):
        fail(f'update ref -> {status}', data)
    print(f'pushed {len(tree)} files to {owner}/{repo}@{branch}: {commit["sha"]}')
    return commit['sha']


def dispatch(owner, repo, token, workflow, inputs):
    status, data = call('POST', f'/repos/{owner}/{repo}/actions/workflows/{workflow}/dispatches', token,
                        {'ref': 'main', 'inputs': inputs})
    if status != 204:
        fail(f'dispatch workflow -> {status}', data)
    print(f'workflow dispatched: {workflow}')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--dir', default=str(Path(__file__).resolve().parent), help='repository directory')
    parser.add_argument('--owner', default=os.environ.get('GITHUB_OWNER', ''))
    parser.add_argument('--repo', default=os.environ.get('GITHUB_REPO', 'UniXNU-iceland-12g'))
    parser.add_argument('--branch', default='main')
    parser.add_argument('--message', default='iceland 12GB+256GB: rebase onto latest upstream + cloud build')
    parser.add_argument('--private', action='store_true')
    parser.add_argument('--dispatch', action='store_true', help='dispatch the macOS lab workflow after push')
    parser.add_argument('--dispatch-only', action='store_true', help='skip the push and only dispatch')
    parser.add_argument('--workflow', default='macos-lab.yml')
    parser.add_argument('--input', action='append', default=[], metavar='KEY=VALUE',
                        help='workflow input (repeatable), e.g. --input soc_repo=you/UniXNU-sm8850-common')
    args = parser.parse_args()

    token = os.environ.get('GITHUB_TOKEN', '')
    if not token:
        fail('set GITHUB_TOKEN first (repo + workflow scopes)')
    if not args.owner:
        fail('set GITHUB_OWNER (or --owner) to the account that owns the repository')

    if not args.dispatch_only:
        ensure_repo(args.owner, args.repo, token, args.private,
                    'OnePlus Pad 3 Pro (OPD2513) 12GB+256GB UniXNU macOS adaptation (26C5035r)')
        publish(Path(args.dir).resolve(), args.owner, args.repo, args.branch, token, args.message)

    if args.dispatch or args.dispatch_only:
        inputs = {}
        for item in args.input:
            key, _, value = item.partition('=')
            inputs[key] = value
        dispatch(args.owner, args.repo, token, args.workflow, inputs)


if __name__ == '__main__':
    main()
