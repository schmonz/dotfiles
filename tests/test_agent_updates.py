import importlib.machinery
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader('agent_updates', str(ROOT / 'scripts/agents'))
spec = importlib.util.spec_from_loader(loader.name, loader)
agents = importlib.util.module_from_spec(spec)
loader.exec_module(agents)


class AgentUpdates(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='agent updater ')
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve() / 'home'
        self.store = self.home / '.local/share/dotfiles-agents'
        self.store.mkdir(parents=True)
        context = patch.multiple(agents, HOME=self.home, STORE=self.store)
        context.start()
        self.addCleanup(context.stop)

    @unittest.skipUnless(shutil.which('git'), 'needs git')
    def test_fetches_stable_release_not_branch_or_prerelease(self):
        upstream = self.store / 'local upstream'
        upstream.mkdir()
        subprocess.check_call(['git', 'init', '-q', upstream])
        env = {**os.environ, 'GIT_AUTHOR_NAME': 'Test', 'GIT_AUTHOR_EMAIL': 'test@example.invalid',
               'GIT_COMMITTER_NAME': 'Test', 'GIT_COMMITTER_EMAIL': 'test@example.invalid'}
        for tag in ('v2.9.0', 'v2.10.0', 'v3.0.0-rc.1'):
            (upstream / 'version').write_text(tag)
            subprocess.check_call(['git', '-C', upstream, 'add', 'version'])
            subprocess.check_call(['git', '-C', upstream, '-c', 'commit.gpgSign=false',
                                   'commit', '-qm', tag], env=env)
            subprocess.check_call(['git', '-C', upstream, '-c', 'tag.gpgSign=false',
                                   'tag', tag], env=env)
        source = {'git': str(upstream), 'channel': 'stable-tags'}
        revision, tree = agents.fetch('example', source, self.store / 'example')
        self.assertEqual((tree / 'version').read_text(), 'v2.10.0')
        self.assertEqual(agents.fetch('example', source, self.store / 'example'), (revision, tree))

    def test_switches_one_shared_checkout_and_rolls_back_after_refresh_failure(self):
        base = self.store / 'packages/superpowers'
        old, new = base / 'releases/old', base / 'releases/new'
        old.mkdir(parents=True)
        new.mkdir(parents=True)
        agents.swap_link(base / 'current', old)
        agents.write_json(base / 'state.json', {'revision': 'old', 'versions': {'agy': '1', 'claude': '1'}})
        calls = []

        def refresh(client, package, root, version):
            calls.append((client, (root / 'current').resolve().name, version))
            if client == 'claude' and version == '2':
                raise RuntimeError('registration failed')

        with patch.multiple(agents, fetch=lambda *args: ('new', new),
                            plugin_versions=lambda *args: {'agy': '2', 'claude': '2'},
                            plugin_entries=lambda *args: [], register=refresh):
            with self.assertRaisesRegex(RuntimeError, 'registration failed'):
                agents.update_package('superpowers', {}, ['agy', 'claude'])
        self.assertEqual(calls, [('agy', 'new', '2'), ('claude', 'new', '2'),
                                 ('agy', 'old', '1'), ('claude', 'old', '1')])
        self.assertEqual((base / 'current').resolve(), old)
        self.assertEqual(agents.read_json(base / 'state.json')['revision'], 'old')

    def test_hold_does_not_contact_upstream(self):
        base = self.store / 'packages/example'
        base.mkdir(parents=True)
        (base / 'hold').touch()
        with patch.object(agents, 'fetch', side_effect=AssertionError('fetch on hold')):
            agents.update_package('example', {}, [])

    def test_copy_uses_real_skill_directory_for_agy_and_refuses_local_edits(self):
        source = self.store / 'upstream'
        source.mkdir()
        (source / 'SKILL.md').write_text('first')
        agents.agy_skill('example', source)
        installed = self.home / '.gemini/config/plugins/dotfiles-workflow/skills/example'
        self.assertFalse(installed.is_symlink())
        (source / 'SKILL.md').write_text('second')
        agents.agy_skill('example', source)
        self.assertEqual((installed / 'SKILL.md').read_text(), 'second')
        (installed / 'SKILL.md').write_text('local')
        with self.assertRaisesRegex(RuntimeError, 'edited skill'):
            agents.agy_skill('example', source)
        self.assertEqual((installed / 'SKILL.md').read_text(), 'local')

    def test_schedule_replaces_only_its_own_cron_entry(self):
        listing = subprocess.CompletedProcess([], 0, '0 1 * * * other\nold # dotfiles-agents-daily\n', '')
        with patch.object(agents.subprocess, 'run', side_effect=[listing, None]) as run:
            agents.schedule()
        crontab = run.call_args.kwargs['input'] if hasattr(run.call_args, 'kwargs') else run.call_args[1]['input']
        self.assertTrue(crontab.startswith('0 1 * * * other\n17 4 * * * '))
        self.assertEqual(crontab.count('# dotfiles-agents-daily'), 1)
        self.assertTrue((self.store / 'daily-update').stat().st_mode & 0o100)

    def test_refuses_unmanaged_plugin_instead_of_overwriting(self):
        new = self.store / 'fetched'
        new.mkdir()
        with patch.multiple(agents, fetch=lambda *args: ('new', new),
                            plugin_versions=lambda *args: {'agy': '2'},
                            plugin_entries=lambda *args: [{'name': 'superpowers', 'version': '1'}]):
            with self.assertRaisesRegex(RuntimeError, 'migrate that plugin explicitly'):
                agents.update_package('superpowers', {}, ['agy'])
        self.assertFalse((self.store / 'packages/superpowers/current').exists())
