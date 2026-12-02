"""Project-local snapshots, managed-content planning, and guarded writes (POSIX, stdlib only)."""
import copy
import difflib
import hashlib
import json
import os
import re
import secrets
import stat
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

MANIFEST = Path('.agent-team.json')
FORMAT = 1
DIGEST = re.compile(r'[0-9a-f]{64}')
BEGIN = re.compile(r'(?m)^<!-- agent-team:begin ([a-z0-9-]+) -->\r?\n')
HEADING = re.compile(r'(?m)^#{1,6} .*')


def digest(data):
    return hashlib.sha256(data.encode('utf-8')).hexdigest()


def identity(st):
    return st.st_dev, st.st_ino


def signature(st):
    return identity(st), st.st_mode, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def mount_id(fd):
    # Linux exposes mount IDs, including for bind mounts on the same device. Other
    # POSIX hosts still get symlink, directory-identity and cross-device checks.
    try:
        with open(f'/proc/self/fdinfo/{fd}', encoding='ascii') as info:
            return next((line.split()[1] for line in info if line.startswith('mnt_id:')), None)
    except OSError:
        return None


def crosses_mount(parent_fd, child_fd):
    if os.fstat(parent_fd).st_dev != os.fstat(child_fd).st_dev:
        return True
    parent, child = mount_id(parent_fd), mount_id(child_fd)
    return parent is not None and child is not None and parent != child


@dataclass(frozen=True)
class Snapshot:
    content: str
    signature: tuple

    @property
    def mode(self):
        return stat.S_IMODE(self.signature[1])


class Project:
    """Open one path component at a time with no symlink following; pin every observed directory."""
    def __init__(self, path):
        if not hasattr(os, 'O_NOFOLLOW') or os.open not in os.supports_dir_fd:
            raise ValueError('Safe installs require POSIX directory descriptors (use WSL on Windows)')
        self.path = path.absolute()
        self.directories = {}
        self.created = []
        if '..' in self.path.parts:
            raise ValueError('Use a project path without ".." components')
        with self._directory(self.path.parts[1:]):
            pass

    @contextmanager
    def _directory(self, parts, *, create=False, planning=False):
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fd = os.open('/', flags)
        try:
            for i, name in enumerate(parts):
                key = parts[:i + 1]
                known = key in self.directories
                expected = self.directories.get(key)
                try:
                    child = os.open(name, flags, dir_fd=fd)
                except FileNotFoundError:
                    if known and expected is not None:
                        raise ValueError(f'Destination directory disappeared: /{"/".join(key)}') from None
                    if not create:
                        if planning:
                            for n in range(i + 1, len(parts) + 1):
                                self.directories.setdefault(parts[:n], None)
                        raise
                    os.mkdir(name, dir_fd=fd)
                    self.created.append('/' + '/'.join(key))
                    child = os.open(name, flags, dir_fd=fd)
                    known = False
                except OSError as ex:
                    raise ValueError(f'Unsafe or inaccessible destination directory /{"/".join(key)}: '
                                     f'{ex.strerror}') from ex
                if i >= len(self.path.parts) - 1 and crosses_mount(fd, child):
                    os.close(child)
                    raise ValueError(f'Unsafe mount redirect under project: /{"/".join(key)}')
                os.close(fd)
                fd = child
                actual = identity(os.fstat(fd))
                if known and expected != actual:
                    raise ValueError(f'Destination directory changed: /{"/".join(key)}')
                self.directories[key] = actual
            yield fd
        finally:
            os.close(fd)

    def parent(self, rel, **kwargs):
        if rel.is_absolute() or not rel.parts or '..' in rel.parts:
            raise ValueError(f'Invalid project-relative destination: {rel}')
        return self._directory(self.path.parts[1:] + rel.parts[:-1], **kwargs)

    @staticmethod
    def _snapshot(fd, rel):
        try:
            st = os.stat(rel.name, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            return None
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f'Unsafe destination (expected a regular file, not a link or directory): {rel}')
        try:
            entry = os.open(rel.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        except FileNotFoundError:
            raise ValueError(f'Destination disappeared while reading: {rel}') from None
        with os.fdopen(entry, 'rb') as f:
            if crosses_mount(fd, f.fileno()):
                raise ValueError(f'Unsafe mount redirect under project: {rel}')
            if signature(os.fstat(f.fileno())) != signature(st):
                raise ValueError(f'Destination changed while reading: {rel}')
            data = f.read()
            if signature(os.fstat(f.fileno())) != signature(st):
                raise ValueError(f'Destination changed while reading: {rel}')
        return Snapshot(data.decode('utf-8'), signature(st))

    def read(self, rel):
        try:
            with self.parent(rel, planning=True) as fd:
                return self._snapshot(fd, rel)
        except FileNotFoundError:
            return None

    def names(self, folder):
        try:
            with self.parent(folder / 'unused', planning=True) as fd:
                return sorted(os.listdir(fd))
        except FileNotFoundError:
            return []

    def write(self, rel, old, content):
        with self.parent(rel, create=True) as fd:
            if self._snapshot(fd, rel) != old:
                raise ValueError(f'Destination changed since planning: {rel}')
            temporary = f'.agent-team-{secrets.token_hex(12)}.tmp' if old else rel.name
            entry = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                            0o666, dir_fd=fd)
            created = identity(os.fstat(entry))
            committed = False
            try:
                with os.fdopen(entry, 'wb') as f:
                    f.write(content.encode('utf-8'))
                    f.flush()
                    if old:
                        os.fchmod(f.fileno(), old.mode)
                    elif content.startswith('#!'):
                        os.fchmod(f.fileno(), stat.S_IMODE(os.fstat(f.fileno()).st_mode) | 0o111)
                    os.fsync(f.fileno())
                # Reopen the parent from the filesystem root to detect redirects during staging.
                with self.parent(rel) as check_fd:
                    staged = os.stat(temporary, dir_fd=check_fd, follow_symlinks=False)
                    if identity(staged) != created or not stat.S_ISREG(staged.st_mode):
                        raise ValueError(f'Staged destination changed: {rel}')
                    if old:
                        if self._snapshot(check_fd, rel) != old:
                            raise ValueError(f'Destination changed since planning: {rel}')
                        os.replace(temporary, rel.name, src_dir_fd=fd, dst_dir_fd=fd)
                    committed = True
            finally:
                if not committed:
                    try:
                        if identity(os.stat(temporary, dir_fd=fd, follow_symlinks=False)) == created:
                            os.unlink(temporary, dir_fd=fd)
                    except FileNotFoundError:
                        pass


def load_manifest(snapshot):
    records = json.loads(snapshot.content) if snapshot else {'format': FORMAT, 'files': {}, 'sections': {}}
    if (not isinstance(records, dict) or type(records.get('format')) is not int or records['format'] != FORMAT
            or set(records) != {'format', 'files', 'sections'}):
        raise ValueError(f'{MANIFEST}: unsupported or invalid managed-content format')
    for field in ('files', 'sections'):
        if not isinstance(records[field], dict):
            raise ValueError(f'{MANIFEST}: invalid {field} records')
        for path, values in records[field].items():
            rel = Path(path)
            if rel.is_absolute() or not rel.parts or '..' in rel.parts or str(rel) != path or rel == MANIFEST:
                raise ValueError(f'{MANIFEST}: invalid path {path!r}')
            if field == 'files':
                values = {'file': values}
            if (not isinstance(values, dict)
                    or any(not re.fullmatch(r'[a-z0-9-]+', key)
                           or not isinstance(h, str) or not DIGEST.fullmatch(h) for key, h in values.items())):
                raise ValueError(f'{MANIFEST}: invalid hash for {path!r}')
    return records


def diff(label, current, wanted):
    # splitlines() also makes the final newline significant via unified_diff's input.
    lines = difflib.unified_diff(current.splitlines(keepends=True), wanted.splitlines(keepends=True),
                                 fromfile=f'{label} (on disk)', tofile=f'{label} (generated)')
    for line in lines:
        print(line, end='' if line.endswith('\n') else '\n\\ No newline at end of file\n')


def wrapped(key, content):
    return f'<!-- agent-team:begin {key} -->\n{content}<!-- agent-team:end {key} -->\n'


def locate(text, key, heading):
    """Find a unique marked span or the legacy text under the same heading."""
    starts = [m for m in BEGIN.finditer(text) if m[1] == key]
    end = re.compile(rf'(?m)^<!-- agent-team:end {key} -->(?:\r?\n|$)')
    ends = list(end.finditer(text))
    if starts or ends:
        if (len(starts) != 1 or len(ends) != 1 or starts[0].end() > ends[0].start()
                or BEGIN.search(text, starts[0].end(), ends[0].start())):
            return 'broken', None
        return 'marked', (starts[0].start(), ends[0].end(), text[starts[0].end():ends[0].start()])
    if not heading:
        return 'missing', None
    matches = list(re.finditer(rf'(?m)^{re.escape(heading)}(?:\r?\n|$)', text))
    if len(matches) > 1:
        return 'broken', None
    if not matches:
        return 'missing', None
    m = matches[0]
    level = len(heading) - len(heading.lstrip('#'))
    following = (h.start() for h in HEADING.finditer(text, m.end())
                 if len(h[0]) - len(h[0].lstrip('#')) <= level)
    boundary = min(next(following, len(text)), next((begin.start() for begin in BEGIN.finditer(text, m.end())), len(text)))
    # Blank separators belong to the document, not the section.
    end_pos = boundary
    while end_pos >= m.end() + 2 and text[end_pos - 2:end_pos] == '\n\n':
        end_pos -= 1
    return 'legacy', (m.start(), end_pos, text[m.start():end_pos])


class Plan:
    def __init__(self, project, check, refresh, skip):
        self.project, self.check, self.refresh, self.skip = project, check, refresh, skip
        self.manifest = project.read(MANIFEST)
        self.records = load_manifest(self.manifest)
        self.original_records = copy.deepcopy(self.records)
        self.changes = {}
        self.drift = False
        self.conflicts = []

    def classify(self, label, old, new, recorded):
        if old is None:
            state = 'locally modified managed' if recorded else 'missing'
        elif recorded is None:
            state = 'legacy or untracked'
        elif digest(old) != recorded:
            state = 'locally modified managed'
        else:
            state = 'current' if old == new else 'stale managed'
        self.drift |= state != 'current'
        suffix = ' (missing on disk)' if old is None and recorded else ''
        print(f'{state.upper():24} {label}{suffix}')
        if old != new and (self.check or self.refresh):
            diff(label, old or '', new)
        if state == 'locally modified managed' or (state == 'legacy or untracked' and old != new):
            print('  Preserved. Review the diff and use the manual migration steps in the agent-team README.')
        elif state == 'legacy or untracked':
            print('  Exact match. Use --refresh-managed to adopt.')
        return state

    def file(self, rel, wanted):
        old = self.project.read(rel)
        current = old.content if old else None
        tracked = self.records['files']
        state = self.classify(str(rel), current, wanted, tracked.get(str(rel)))
        if not self.check:
            if state == 'missing' or (self.refresh and state == 'stale managed'):
                self.changes[rel] = old, wanted
                tracked[str(rel)] = digest(wanted)
            elif self.refresh and state == 'legacy or untracked' and current == wanted:
                tracked[str(rel)] = digest(wanted)
            elif (not self.refresh and not self.skip and state != 'current' and current != wanted):
                self.conflicts.append(rel)

    def sections(self, rel, blocks, *, prefix='', patterns=False, legacy_note=False, obsolete=()):
        """Blocks are (id, legacy heading or line, generated content, equivalent legacy lines)."""
        old = self.project.read(rel)
        current = text = old.content if old else prefix
        tracked = self.records['sections'].setdefault(str(rel), {})
        desired = '\n'.join(content for _, _, content, _ in blocks)
        if old and legacy_note and not BEGIN.search(text) and re.search(r'(?m)^\| Role \|', text):
            self.classify(str(rel), text, desired, None)
            return
        for heading in obsolete:
            kind, span = locate(text, 'obsolete', heading)
            if span:
                self.classify(f'{rel} [{heading}]', span[2], '', None)
            elif kind == 'broken':
                self.drift = True
                print(f'LEGACY OR UNTRACKED      {rel} [{heading}] (ambiguous; review manually)')
        custom = text
        for key, heading, wanted, aliases in blocks:
            label = f'{rel} [{key}]'
            recorded = tracked.get(key)
            is_line = patterns or heading == '@AGENTS.md'
            if is_line:
                allowed = {heading, *aliases}
                def match_line(line):
                    # Git preserves leading spaces but trims unescaped trailing ASCII
                    # spaces. Unlike Markdown import indentation, leading spaces are data.
                    return line.rstrip('\r\n').rstrip(' ') if patterns else line.strip()

                matches = [(m.start(), m.end(), m[0]) for m in re.finditer(r'(?m)^.+\n?|^\n', text)
                           if match_line(m[0]) in allowed]
                kind = ('legacy' if len(matches) == 1 else 'broken' if matches else 'missing')
                span = matches[0] if len(matches) == 1 else None
                if not patterns and BEGIN.search(text):
                    mark, mark_span = locate(text, key, None)
                    if mark != 'missing':
                        kind, span = mark, mark_span
            else:
                kind, span = locate(text, key, heading)
            if kind == 'broken':
                print(f'{"LOCALLY MODIFIED MANAGED" if recorded else "LEGACY OR UNTRACKED":24} {label} '
                      '(duplicate or broken boundaries; review manually)')
                diff(label, text, wanted)
                self.drift = True
                continue
            actual = span[2] if span else None
            if span:
                entire = text[span[0]:span[1]]
                custom = custom.replace(entire, '', 1)
            if kind != 'marked' and recorded and not patterns:
                print(f'LOCALLY MODIFIED MANAGED {label} (managed markers missing; review manually)')
                diff(label, actual or '', wanted)
                self.drift = True
                continue
            if not recorded and is_line and actual and actual.strip() != heading:
                print(f'CUSTOM                   {label} (equivalent line preserved)')
                continue
            state = self.classify(label, actual, wanted, recorded)
            if self.check:
                continue
            adopt = self.refresh and state == 'legacy or untracked' and actual == wanted
            if state == 'missing' or (self.refresh and state == 'stale managed') or adopt:
                content = wanted if patterns else wrapped(key, wanted)
                if span:
                    text = text[:span[0]] + content + text[span[1]:]
                else:
                    separator = '' if not text or text.endswith('\n\n') else (
                        ('' if patterns else '\n') if text.endswith('\n') else ('\n' if patterns else '\n\n'))
                    text += separator + content
                tracked[key] = digest(wanted)
        if old and custom.strip():
            print(f'CUSTOM                   {rel} (content outside selected managed sections; preserved)')
        if not tracked:
            self.records['sections'].pop(str(rel), None)
        if not self.check and text != current:
            self.changes[rel] = old, text

    def finish(self):
        if self.check:
            return 1 if self.drift else 0
        if self.conflicts:
            print('Conflicts detected; nothing changed:', file=sys.stderr)
            for rel in self.conflicts:
                print(f'  {rel}', file=sys.stderr)
            print('Use --skip-existing to leave conflicts untouched or --refresh-managed to plan an upgrade.',
                  file=sys.stderr)
            return 2
        if self.records != self.original_records:
            serialized = json.dumps(self.records, sort_keys=True, indent=2) + '\n'
            self.changes[MANIFEST] = self.manifest, serialized
        return 0

    def apply(self):
        done = []
        for rel, (old, content) in self.changes.items():
            try:
                self.project.write(rel, old, content)
            except (OSError, ValueError) as ex:
                print(f'Install stopped at {rel}: {ex}', file=sys.stderr)
                print('Changed by this run: ' + (', '.join(map(str, done)) or 'none'), file=sys.stderr)
                print('Writes not completed: ' + ', '.join(str(p) for p in self.changes if p not in done),
                      file=sys.stderr)
                if self.project.created:
                    print('Directories created (may remain): ' + ', '.join(self.project.created), file=sys.stderr)
                print('The installer does not roll back earlier writes. Run --check before retrying.', file=sys.stderr)
                return 2
            done.append(rel)
            print(f'WROTE {rel}')
        return 0
