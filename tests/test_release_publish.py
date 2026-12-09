"""Exercise publication and interrupted retries against a local GitHub CLI fixture."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SHA = 'a' * 40
VERSION = '9.8.7'
PACKAGE = f'szu-campus-keepalive-{VERSION}-windows-setup.exe'


def fake_gh():
    state_path = Path(os.environ['PUBLISH_TEST_STATE'])
    state = json.loads(state_path.read_text(encoding='utf-8'))
    arguments = sys.argv[2:]
    output = ''
    error = False
    def option(name, default=None):
        return arguments[arguments.index(name) + 1] if name in arguments else default
    def save():
        state_path.write_text(json.dumps(state), encoding='utf-8')
    if arguments[0] == 'api':
        endpoint = next(x for x in arguments[1:] if x.startswith('repos/'))
        method = option('--method', 'GET')
        fields = dict(x.split('=', 1) for index, x in enumerate(arguments)
                      if index and arguments[index - 1] in ('-f', '-F'))
        if '/git/ref/heads/' in endpoint:
            error = state.get('head_error', False)
            output = state['head']
        elif '/git/ref/tags/' in endpoint:
            error = not state.get('tag')
            output = state.get('tag', '')
        elif endpoint.endswith('/git/refs'):
            state['tag'] = fields['sha']
        elif '/git/refs/tags/' in endpoint:
            error = not state.get('tag')
            if not error:
                state['tag'] = fields['sha']
        elif '/releases/assets/' in endpoint:
            asset_id = int(endpoint.rsplit('/', 1)[1])
            asset = next(x for x in state['assets'] if x['id'] == asset_id)
            if method == 'DELETE':
                state['assets'].remove(asset)
            else:
                if fields.get('name') == PACKAGE and state.get('fail_rename'):
                    state['fail_rename'] = False
                    error = True
                else:
                    asset.update(fields)
        elif endpoint.endswith('/assets'):
            # --jq returns the IDs/names selected by the publishing script.
            query = option('--jq', '')
            if 'select(.name ==' in query:
                name = query.split('select(.name == ', 1)[1].split(')', 1)[0]
                name = json.loads(name)
                output = '\n'.join(str(x['id']) for x in state['assets'] if x['name'] == name)
            else:
                output = '\n'.join(f"{x['id']}\t{x['name']}" for x in state['assets'])
    elif arguments[:2] == ['release', 'view']:
        error = not state.get('release')
        output = '1' if not error else ''
    elif arguments[:2] == ['release', 'create']:
        state['release'] = True
        state['draft'] = True
    elif arguments[:2] == ['release', 'upload']:
        path = Path(arguments[3])
        name = path.name
        if '--clobber' in arguments:
            state['assets'] = [x for x in state['assets'] if x['name'] != name]
        if state.get('fail_upload'):
            state['fail_upload'] = False
            error = True
        else:
            state['assets'] = [x for x in state['assets'] if x['name'] != name]
            state['next_id'] += 1
            state['assets'].append({'id': state['next_id'], 'name': name,
                                    'data': path.read_bytes().hex()})
    elif arguments[:2] == ['release', 'download']:
        name = option('--pattern')
        asset = next(x for x in state['assets'] if x['name'] == name)
        destination = Path(option('--dir')) / name
        destination.write_bytes(bytes.fromhex(asset['data']))
    elif arguments[:2] == ['release', 'edit']:
        state['draft'] = False
        if '--notes-file' in arguments:
            state['notes'] = Path(option('--notes-file')).read_text(encoding='utf-8')
        elif '--notes' in arguments:
            state['notes'] = option('--notes')
    else:
        raise AssertionError(arguments)
    state['calls'].append(arguments)
    save()
    if output:
        print(output)
    return 1 if error else 0


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.bash = shutil.which('bash')
        if not self.bash and os.name == 'nt':
            git = shutil.which('git')
            candidate = Path(git).parent.parent / 'bin/bash.exe' if git else Path('missing')
            if candidate.is_file():
                self.bash = str(candidate)
        if not self.bash:
            self.skipTest('Bash is required for the release workflow')
        self.temp = tempfile.TemporaryDirectory(prefix='campus-release-')
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        (self.folder / 'dist').mkdir()
        (self.folder / 'dist' / PACKAGE).write_bytes(b'new downloadable program')
        self.state_path = self.folder / 'state.json'
        self.state = {'head': SHA, 'tag': 'b' * 40, 'release': True, 'draft': False,
                      'next_id': 1, 'assets': [{'id': 1, 'name': PACKAGE,
                                              'data': b'old working program'.hex()}], 'calls': []}

    def run_publish(self):
        self.state_path.write_text(json.dumps(self.state), encoding='utf-8')
        script = ROOT / 'tools/publish_downloads.sh'
        if script.exists():
            body = script.read_text(encoding='utf-8')
        else:
            workflow = (ROOT / '.github/workflows/tests.yml').read_text(encoding='utf-8')
            body = workflow.split('Publish separate platform pages', 1)[1].split('run: |\n', 1)[1]
            body = '\n'.join(line[10:] if line.startswith('          ') else line for line in body.splitlines())
        env = dict(os.environ, PUBLISH_TEST_STATE=self.state_path.as_posix(),
                   PUBLISH_TEST_PYTHON=Path(sys.executable).as_posix(),
                   PUBLISH_TEST_FILE=Path(__file__).resolve().as_posix(),
                   GITHUB_SHA=SHA, GITHUB_REF_NAME='main', CAMPUS_VERSION=VERSION, GH_REPO='test/project', GH_TOKEN='fixture')
        prelude = 'gh() { "$PUBLISH_TEST_PYTHON" "$PUBLISH_TEST_FILE" --fake-gh "$@"; };\n'
        result = subprocess.run([self.bash, '-c', prelude + body], cwd=self.folder,
                                env=env, capture_output=True, text=True, timeout=40)
        self.state = json.loads(self.state_path.read_text(encoding='utf-8'))
        return result

    def assert_published(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.state['tag'], SHA)
        self.assertFalse(self.state['draft'])
        self.assertEqual([(x['name'], bytes.fromhex(x['data'])) for x in self.state['assets']],
                         [(PACKAGE, b'new downloadable program')])
        self.assertIn(SHA, self.state['notes'])
        self.assertIn(hashlib.sha256(b'new downloadable program').hexdigest(), self.state['notes'])

    def test_old_run_cannot_replace_newer_branch_download(self):
        self.state['head'] = 'c' * 40
        result = self.run_publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.state['tag'], 'b' * 40)
        self.assertEqual(bytes.fromhex(self.state['assets'][0]['data']), b'old working program')

    def test_failed_branch_lookup_makes_no_release_changes(self):
        self.state['head_error'] = True
        result = self.run_publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.state['tag'], 'b' * 40)
        self.assertEqual(bytes.fromhex(self.state['assets'][0]['data']), b'old working program')

    def test_draft_without_tag_can_be_resumed(self):
        self.state.update(draft=True, tag=None, assets=[])
        self.assert_published(self.run_publish())

    def test_failed_upload_preserves_previous_download_then_retry_finishes(self):
        self.state['fail_upload'] = True
        self.assertNotEqual(self.run_publish().returncode, 0)
        self.assertEqual(bytes.fromhex(self.state['assets'][0]['data']), b'old working program')
        self.assert_published(self.run_publish())

    def test_interrupted_replacement_keeps_downloads_and_can_be_resumed(self):
        self.state['fail_rename'] = True
        self.assertNotEqual(self.run_publish().returncode, 0)
        self.assertIn(b'old working program', [bytes.fromhex(x['data']) for x in self.state['assets']])
        self.assert_published(self.run_publish())


if __name__ == '__main__':
    if sys.argv[1:2] == ['--fake-gh']:
        raise SystemExit(fake_gh())
    unittest.main()
