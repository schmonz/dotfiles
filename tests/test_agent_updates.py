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
        # Fleet registration is covered by PaseoFleet; keep these tests off any real daemon.
        which = shutil.which
        hide = patch.object(agents.shutil, 'which', lambda name: None if name == 'paseo' else which(name))
        hide.start()
        self.addCleanup(hide.stop)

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

    def test_doctor_reports_paseo_drift_without_plugin_cli(self):
        import contextlib
        import io
        import json
        agents.install('paseo')
        config = self.home / '.paseo/config.json'
        (self.store / 'paseo-reload-pending').unlink()

        def doctor():
            output = io.StringIO()
            with patch.multiple(agents, SOURCES={}, active_clients=lambda: ['paseo'], paseo_self=lambda: 'ultimate-hat',
                                plugin_entries=lambda client: self.fail('no plugin CLI for paseo')), \
                    contextlib.redirect_stdout(output):
                return agents.doctor(), output.getvalue()

        status, output = doctor()
        self.assertEqual(status, 0, output)
        self.assertIn('paseo: configured', output)
        local = json.loads(config.read_text())
        local['agents']['resumeOnStartup'] = False
        config.write_text(json.dumps(local))
        status, output = doctor()
        self.assertEqual(status, 1)
        self.assertIn('paseo: shared preference differs: agents.resumeOnStartup', output)

    def paseo_config(self, text):
        config = self.home / '.paseo/config.json'
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(text)
        return config

    def test_paseo_rejects_non_object_config_naming_the_file(self):
        for text in ('null', '[]', '{bad'):
            config = self.paseo_config(text)
            with self.assertRaisesRegex(ValueError, str(config)):
                agents.install('paseo')
            self.assertEqual(config.read_text(), text)

    def test_paseo_refuses_symlinked_config(self):
        target = self.home / 'elsewhere.json'
        target.write_text('{}')
        config = self.home / '.paseo/config.json'
        config.parent.mkdir(parents=True)
        config.symlink_to(target)
        with self.assertRaisesRegex(RuntimeError, 'unrelated link'):
            agents.install('paseo')
        self.assertEqual(target.read_text(), '{}')

    def test_paseo_leaves_file_untouched_when_already_merged(self):
        agents.install('paseo')
        config = self.home / '.paseo/config.json'
        import json
        local = json.loads(config.read_text())
        local['daemon']['listen'] = '127.0.0.1:6767'
        # Paseo's own formatting differs from ours; an already-merged file must not be rewritten.
        config.write_text(json.dumps(local))
        inode = config.stat().st_ino
        agents.install('paseo')
        self.assertEqual(config.stat().st_ino, inode)
        self.assertEqual(config.read_text(), json.dumps(local))

    def test_paseo_resets_shared_key_changed_after_install(self):
        import json
        agents.install('paseo')
        config = self.home / '.paseo/config.json'
        local = json.loads(config.read_text())
        local['agents']['resumeOnStartup'] = False
        config.write_text(json.dumps(local))
        agents.install('paseo')
        self.assertTrue(json.loads(config.read_text())['agents']['resumeOnStartup'])

    def test_doctor_says_why_a_client_is_not_checked(self):
        import contextlib
        import io
        agents.write_json(agents.STORE / 'clients/codex.json', {'installed': True})
        output = io.StringIO()
        found = {'claude', 'paseo'}
        with patch.object(agents, 'SOURCES', {}), \
                patch.object(agents.shutil, 'which', lambda name: '/bin/' + name if name in found else None), \
                contextlib.redirect_stdout(output):
            agents.doctor()
        lines = output.getvalue().splitlines()
        self.assertIn('claude: CLI found, but not set up from dotfiles here; run make dotfiles-agents-claude', lines)
        self.assertIn('paseo: CLI found, but not set up from dotfiles here; run make dotfiles-agents-paseo', lines)
        self.assertIn('codex: set up from dotfiles, but CLI not on PATH', lines)
        self.assertIn('pi: CLI not on PATH; not set up from dotfiles here', lines)

    def test_doctor_reports_unreadable_paseo_config_and_continues(self):
        import contextlib
        import io
        agents.install('paseo')
        self.paseo_config('{bad')
        output = io.StringIO()
        with patch.multiple(agents, SOURCES={}, active_clients=lambda: []), contextlib.redirect_stdout(output):
            status = agents.doctor()
        self.assertEqual(status, 1)
        self.assertIn('paseo: cannot read', output.getvalue())
        # Managed config without the paseo CLI on PATH is still reported as managed.
        self.assertIn('paseo: configured', output.getvalue())

    @unittest.skipUnless(shutil.which('git'), 'needs git')
    def test_paseo_plugin_path_follows_main_checkout_not_worktree(self):
        trees = self.home / 'trees'
        main = trees / 'dotfiles'
        main.mkdir(parents=True)
        git = lambda *args: subprocess.run(['git', '-C', str(main), *args], check=True, capture_output=True)
        git('init', '-q')
        git('-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '--allow-empty', '-m', 'x')
        worktree = self.home / '.paseo/worktrees/abc/dotfiles-branch'
        git('worktree', 'add', '-q', str(worktree))
        (worktree / 'agents/paseo').mkdir(parents=True)
        for name in ('config.json', 'fleet.json'):
            shutil.copy(ROOT / 'agents/paseo' / name, worktree / 'agents/paseo' / name)
        with patch.object(agents, 'ROOT', worktree.resolve()):
            path = agents.paseo_shared()['plugins']['flat-sessions']['path']
        self.assertEqual(path, str(trees.resolve() / 'paseo-flat-sessions'))


class FakePaseo:
    """Stands in for the paseo CLI talking to a running local daemon."""

    def __init__(self, rows=(), running=True, remotes=None):
        self.rows = [dict(row) for row in rows]
        self.running = running
        self.reload_failures = 0
        self.calls = []
        # address -> FakePaseo for that daemon, or None when unreachable
        self.remotes = remotes or {}

    def __call__(self, *args):
        args = [str(a) for a in args]
        if '--host' in args:
            i = args.index('--host')
            address, rest = args[i + 1], args[:i] + args[i + 2:]
            self.calls.append(args)
            remote = self.remotes.get(address)
            if remote is None:
                raise RuntimeError('DAEMON_UNREACHABLE: ' + address)
            return remote(*rest)
        self.calls.append(args)
        if not self.running:
            raise RuntimeError('paseo host ls --json: DAEMON_NOT_RUNNING')
        import json
        if args[1:3] == ['host', 'ls']:
            return json.dumps(self.rows)
        if args[1:3] == ['host', 'add']:
            meta = dict(m.split('=', 1) for m in args[args.index('--meta') + 1:args.index('--meta') + 2])
            self.rows.append({'registrationId': 'hst_' + args[3], 'label': args[args.index('--label') + 1],
                              'metadata': meta, 'status': 'connecting',
                              'targetDescription': 'tcp://' + args[3]})
            return '{}'
        if args[1:3] == ['host', 'rm']:
            self.rows = [r for r in self.rows if r['registrationId'] != args[3]]
            return ''
        if args[1:3] == ['daemon', 'reload']:
            if self.reload_failures:
                self.reload_failures -= 1
                raise RuntimeError('paseo daemon reload: transient')
            return 'Configuration reloaded.'
        raise AssertionError(args)

    def targets(self):
        return sorted(r['targetDescription'] for r in self.rows)


class PaseoFleet(unittest.TestCase):
    # A fixture, not the real fleet.json, so adding a machine there breaks nothing here.
    FLEET = ['atm-card', 'magnetic-babysitter', 'pet-power-plant', 'ultimate-hat']

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='paseo fleet ')
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve() / 'home'
        self.store = self.home / '.local/share/dotfiles-agents'
        self.store.mkdir(parents=True)
        context = patch.multiple(agents, HOME=self.home, STORE=self.store,
                                 paseo_fleet=lambda: {'port': 6767, 'hosts': list(self.FLEET)})
        context.start()
        self.addCleanup(context.stop)
        me = patch.multiple(agents, paseo_self=lambda: 'ultimate-hat',
                            tailscale_self=lambda: 'ultimate-hat')
        me.start()
        self.addCleanup(me.stop)
        addresses = {'atm-card': '100.64.0.1', 'magnetic-babysitter': '100.64.0.2',
                     'pet-power-plant': '100.64.0.3', 'ultimate-hat': '100.64.0.4'}
        resolve = patch.object(agents.socket, 'gethostbyname', lambda name: addresses[name])
        resolve.start()
        self.addCleanup(resolve.stop)

    def install(self, fake, cli=True):
        with patch.object(agents, 'run', fake), \
                patch.object(agents.shutil, 'which', lambda name: '/bin/' + name if cli else None):
            agents.install('paseo')

    def test_fleet_names_are_allowed_hostnames_alongside_local_ones(self):
        import json
        config = self.home / '.paseo/config.json'
        config.parent.mkdir(parents=True)
        config.write_text(json.dumps({'daemon': {'listen': '127.0.0.1:6767', 'hostnames': ['local.example']}}))
        self.install(FakePaseo(running=False))
        daemon = json.loads(config.read_text())['daemon']
        self.assertEqual(daemon['listen'], '127.0.0.1:6767')
        self.assertEqual(daemon['hostnames'], ['local.example'] + self.FLEET)

    def test_registers_every_other_fleet_host_once(self):
        fake = FakePaseo()
        for _ in range(2):
            self.install(fake)
        self.assertEqual(fake.targets(), ['tcp://atm-card:6767', 'tcp://magnetic-babysitter:6767',
                                          'tcp://pet-power-plant:6767'])
        added = [c for c in fake.calls if c[1:3] == ['host', 'add']]
        self.assertEqual(len(added), 3)
        self.assertTrue(all(c[c.index('--meta') + 1] == 'managed-by=dotfiles' for c in added))

    def test_keeps_unmanaged_registrations_and_removes_stale_managed_ones(self):
        fake = FakePaseo([
            {'registrationId': 'mine', 'label': 'atm', 'metadata': {}, 'status': 'online',
             'targetDescription': 'tcp://atm-card:6767'},
            {'registrationId': 'gone', 'label': 'old', 'metadata': {'managed-by': 'dotfiles'},
             'status': 'offline', 'targetDescription': 'tcp://retired-host:6767'},
            {'registrationId': 'other', 'label': 'build', 'metadata': {}, 'status': 'online',
             'targetDescription': 'tcp://build-box:6767'},
        ])
        self.install(fake)
        self.assertEqual(fake.targets(), ['tcp://atm-card:6767', 'tcp://build-box:6767',
                                          'tcp://magnetic-babysitter:6767', 'tcp://pet-power-plant:6767'])

    def test_reloads_daemon_only_when_config_changed(self):
        fake = FakePaseo()
        self.install(fake)
        self.install(fake)
        reloads = [c for c in fake.calls if c[1:3] == ['daemon', 'reload']]
        self.assertEqual(len(reloads), 1)

    def test_install_succeeds_without_cli_or_running_daemon(self):
        import contextlib
        import io
        for fake, cli in ((FakePaseo(), False), (FakePaseo(running=False), True)):
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                self.install(fake, cli=cli)
            self.assertIn('paseo: fleet hosts not registered', errors.getvalue())
            self.assertTrue((self.home / '.paseo/config.json').is_file())
        self.assertEqual(fake.rows, [])

    def test_doctor_reports_missing_fleet_registration_and_peer_status(self):
        import contextlib
        import io
        fake = FakePaseo()
        self.install(fake)
        fake.rows[0]['status'] = 'online'
        fake.rows.pop()

        output = io.StringIO()
        with patch.multiple(agents, SOURCES={}, active_clients=lambda: [], run=fake), \
                patch.object(agents.shutil, 'which', lambda name: '/bin/' + name), \
                contextlib.redirect_stdout(output):
            status = agents.doctor()
        self.assertEqual(status, 1)
        self.assertIn('paseo: atm-card: online', output.getvalue())
        self.assertIn('paseo: magnetic-babysitter: connecting', output.getvalue())
        self.assertIn('paseo: pet-power-plant: not registered', output.getvalue())

    def test_retries_reload_that_failed_after_config_changed(self):
        import contextlib
        import io
        fake = FakePaseo()
        fake.reload_failures = 1
        with contextlib.redirect_stderr(io.StringIO()):
            self.install(fake)
        self.install(fake)
        self.install(fake)
        reloads = [c for c in fake.calls if c[1:3] == ['daemon', 'reload']]
        self.assertEqual(len(reloads), 2)

    def test_allow_any_hostname_stays_and_legacy_allowed_hosts_are_kept(self):
        import json
        config = self.home / '.paseo/config.json'
        config.parent.mkdir(parents=True)
        for local, expected in (({'hostnames': True}, True),
                                ({'allowedHosts': ['lan-name']}, ['lan-name'] + self.FLEET)):
            config.write_text(json.dumps({'daemon': local}))
            self.install(FakePaseo(running=False))
            self.assertEqual(json.loads(config.read_text())['daemon']['hostnames'], expected)
            self.assertEqual(list(agents.differences(json.loads(config.read_text()),
                                                     agents.paseo_wanted(json.loads(config.read_text())))), [])

    def test_doctor_warns_when_this_machine_is_not_in_the_fleet(self):
        import contextlib
        import io
        self.install(FakePaseo())
        output = io.StringIO()
        with patch.multiple(agents, SOURCES={}, active_clients=lambda: [], run=FakePaseo(),
                            paseo_self=lambda: 'ultimate-hat-1'), \
                patch.object(agents.shutil, 'which', lambda name: '/bin/' + name), \
                contextlib.redirect_stdout(output):
            self.assertEqual(agents.doctor(), 1)
        self.assertIn('paseo: this machine (ultimate-hat-1) is not in fleet.json', output.getvalue())


    def test_stopped_daemon_needs_no_reload(self):
        fake = FakePaseo(running=False)
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()):
            self.install(fake)
        self.assertFalse((self.store / 'paseo-reload-pending').exists())

    def test_tells_each_reachable_peer_about_this_machine_once(self):
        import contextlib
        import io
        atm, magnetic = FakePaseo(), FakePaseo([{
            'registrationId': 'x', 'label': 'hat', 'metadata': {}, 'status': 'online',
            'targetDescription': 'tcp://ultimate-hat:6767'}])
        fake = FakePaseo(remotes={'100.64.0.1:6767': atm, '100.64.0.2:6767': magnetic})
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            self.install(fake)
            self.install(fake)
        self.assertEqual(atm.targets(), ['tcp://ultimate-hat:6767'])
        added = [c for c in atm.calls if c[1:3] == ['host', 'add']]
        self.assertEqual(len(added), 1)
        self.assertEqual(added[0][added[0].index('--meta') + 1], 'managed-by=dotfiles')
        self.assertEqual(magnetic.targets(), ['tcp://ultimate-hat:6767'])
        self.assertIn('paseo: pet-power-plant not told about this machine', errors.getvalue())
        # Remote calls name the peer, never this machine's home.
        self.assertTrue(all('--home' not in c for c in fake.calls if '--host' in c))

    def test_machine_outside_fleet_does_not_announce_itself(self):
        import contextlib
        import io
        atm = FakePaseo()
        fake = FakePaseo(remotes={'100.64.0.1:6767': atm})
        with patch.multiple(agents, paseo_self=lambda: 'stranger', tailscale_self=lambda: 'stranger'), \
                contextlib.redirect_stderr(io.StringIO()):
            self.install(fake)
        self.assertEqual(atm.rows, [])

    def test_unresolvable_peer_is_skipped_with_a_warning(self):
        import contextlib
        import io
        atm = FakePaseo()
        fake = FakePaseo(remotes={'100.64.0.1:6767': atm})

        def resolve(name):
            if name == 'magnetic-babysitter':
                raise OSError('nodename nor servname provided')
            return {'atm-card': '100.64.0.1', 'pet-power-plant': '100.64.0.3'}[name]
        errors = io.StringIO()
        with patch.object(agents.socket, 'gethostbyname', resolve), contextlib.redirect_stderr(errors):
            self.install(fake)
        self.assertEqual(atm.targets(), ['tcp://ultimate-hat:6767'])
        self.assertIn('paseo: magnetic-babysitter not told about this machine', errors.getvalue())


    def test_never_announces_to_an_address_outside_tailscale(self):
        import contextlib
        import io
        lan = FakePaseo()
        fake = FakePaseo(remotes={'192.168.1.50:6767': lan})
        errors = io.StringIO()
        with patch.object(agents.socket, 'gethostbyname', lambda name: '192.168.1.50'), \
                contextlib.redirect_stderr(errors):
            self.install(fake)
        self.assertEqual(lan.calls, [])
        self.assertIn('not a Tailscale address', errors.getvalue())

    def test_does_not_announce_a_name_guessed_without_tailscale(self):
        import contextlib
        import io
        atm = FakePaseo()
        fake = FakePaseo(remotes={'100.64.0.1:6767': atm})
        errors = io.StringIO()
        with patch.object(agents, 'tailscale_self', lambda: None), contextlib.redirect_stderr(errors):
            self.install(fake)
        self.assertEqual(atm.calls, [])
        self.assertIn('not announced', errors.getvalue())


class PaseoSelf(unittest.TestCase):
    def test_prefers_tailscale_magicdns_name(self):
        status = '{"Self": {"HostName": "Ultimate Hat", "DNSName": "ultimate-hat-1.tail0.ts.net."}}'
        with patch.object(agents, 'run', lambda *args: status), \
                patch.object(agents.shutil, 'which', lambda name: '/bin/' + name):
            self.assertEqual(agents.paseo_self(), 'ultimate-hat-1')

    def test_falls_back_to_short_hostname_without_tailscale(self):
        with patch.object(agents.shutil, 'which', lambda name: None), \
                patch.object(agents.os, 'access', lambda path, mode: False), \
                patch.object(agents.socket, 'gethostname', lambda: 'Atm-Card.local'):
            self.assertEqual(agents.paseo_self(), 'atm-card')


    def test_uses_mac_app_cli_when_tailscale_is_not_on_path(self):
        app = agents.TAILSCALE_APP
        status = '{"Self": {"DNSName": "magnetic-babysitter.tail0.ts.net."}}'
        calls = []

        def run(*args):
            calls.append(args)
            return status
        with patch.object(agents, 'run', run), \
                patch.object(agents.shutil, 'which', lambda name: None), \
                patch.object(agents.os, 'access', lambda path, mode: str(path) == str(app)):
            self.assertEqual(agents.tailscale_self(), 'magnetic-babysitter')
        self.assertEqual(str(calls[0][0]), str(app))

    def test_no_tailscale_cli_anywhere_means_unknown_name(self):
        with patch.object(agents.shutil, 'which', lambda name: None), \
                patch.object(agents.os, 'access', lambda path, mode: False):
            self.assertIsNone(agents.tailscale_self())
