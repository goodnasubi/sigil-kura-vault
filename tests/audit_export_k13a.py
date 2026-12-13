"""K12a のダミー状態像のコピーを使う実バイナリ試験。"""
from export_readers_k15a import audit_show, audit_invalid

import io
import os
import resource
import signal
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory


def take(stream, size):
    data = stream.read(size)
    assert len(data) == size
    return data


def number(stream):
    return int.from_bytes(take(stream, 4), "big")


def field(stream):
    return take(stream, number(stream))


def read_export(data):
    stream = io.BytesIO(data)
    assert take(stream, 5) == b"KEXP1"
    logs = []
    for _ in range(2):
        start = stream.tell()
        prev = bytes(32)
        for seq in range(number(stream)):
            pos = stream.tell()
            fields = [field(stream) for _ in range(7)]
            digest = sha256(b"kura-audit-v1:" + data[pos:stream.tell()]).digest()
            assert fields[0] == seq.to_bytes(4, "big")
            for index in (1, 2, 4):
                assert 1 <= len(fields[index]) <= 256
                fields[index].decode("utf-8")
            assert len(fields[3]) == 4 and len(fields[5]) == 32
            assert fields[6] == prev and field(stream) == digest
            prev = digest
        logs.append(data[start:stream.tell()])
    assert not stream.read()
    return logs


def original(state):
    stream = io.BytesIO(state)
    assert take(stream, 5) in (b"KENT1", b"KENT2")
    _, _, gate, book, _, approval = [field(stream) for _ in range(6)]
    g = io.BytesIO(gate)
    assert take(g, 5) == b"KGAT1"
    for _ in range(number(g) * 9):
        field(g)
    gate_log = field(g)
    assert gate_log[:5] == approval[:5] == b"KAUD2"
    assert book[:9] == b"KAPB1" + (1).to_bytes(4, "big")
    return [gate_log[13:], approval[13:]], field(io.BytesIO(book[9:]))


def limit_write():
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (32, 32))


cli, fixture = sys.argv[1:]
root = Path(fixture)
key = root / "kek"
with TemporaryDirectory() as folder:
    d = Path(folder)
    state, out = d / "state", d / "export"
    state.write_bytes((root / "state.orig").read_bytes())
    state.chmod(0o600)
    export = [cli, "audit-export", state, key]

    def reject(args, reasons, **kwargs):
        proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=10, **kwargs)
        assert proc.returncode > 0 and proc.stdout.splitlines()[-1] in reasons, proc

    def verify():
        for side in ("gate", "approval"):
            subprocess.check_call([cli, "checkpoint", "verify", state, key,
                                   root / "pub", side, root / (side + ".cp")])

    subprocess.check_call([cli, "init", d / "fresh", key, "600"])
    subprocess.check_call([cli, "audit-export", d / "fresh", key, d / "empty"])
    assert read_export((d / "empty").read_bytes()) == [bytes(4), bytes(4)]
    audit_show(cli, d / "empty", [bytes(4), bytes(4)])

    before = state.read_bytes()
    verify()
    assert subprocess.check_output(export + [out]) == b"ok\n"
    assert out.stat().st_mode & 0o777 == 0o600
    assert state.read_bytes() == before
    verify()
    data = out.read_bytes()
    logs, token_hash = original(before)
    # 件数から末尾ハッシュまで、長さ欄も含め全バイトを比較。
    assert read_export(data) == logs
    assert [number(io.BytesIO(log)) for log in logs] == [1, 2]
    shown = audit_show(cli, out, logs)
    audit_invalid(cli, out, logs)
    assert state.read_bytes() == before
    for secret in [b"dummy-k12a-bin-secret-VAL", b"dummy-k12a-bin-arg1",
                   token_hash, *((root / f).read_bytes() for f in ("reg", "app", "kek", "sk"))]:
        assert secret not in data + shown
    assert all(sha256(shown[i:i+32]).digest() != token_hash for i in range(len(shown)-31))
    # 承認簿は乱数トークンのハッシュだけを保持。全 32 バイト窓で原本の混入も調べる。
    assert all(sha256(data[i:i+32]).digest() != token_hash for i in range(len(data)-31))

    for bad in (b"KEXP2" + data[5:], data[:-1], data + b"x",
                data[:9] + bytes(4) + data[13:], data[:-1] + bytes([data[-1] ^ 1])):
        try:
            read_export(bad)
        except AssertionError:
            continue
        raise AssertionError("不正な書き出しを受理")

    hard, sym = d / "hard", d / "sym"
    os.link(out, hard)
    sym.symlink_to(out)
    for path in (out, folder + "/./export", hard, sym, state, key):
        reject(export + [path], (b"already_exists", b"io", b"bad_output_file"))
        assert hard.read_bytes() == out.read_bytes() == data and sym.is_symlink()
        assert os.path.samefile(hard, out)

    dangling = d / "dangling"
    dangling.symlink_to(d / "missing")
    reject(export + [dangling], (b"io", b"already_exists"))
    assert dangling.is_symlink() and not dangling.exists()

    for log in logs:
        damaged = bytearray(before)
        damaged[before.index(log) + len(log) - 1] ^= 1
        state.write_bytes(damaged)
        reject(export + [d / "broken"], (b"bad_state_file",))
        assert not (d / "broken").exists()
    state.write_bytes(before)
    reject(export + [d / "short"], (b"io",), preexec_fn=limit_write)
    assert not (d / "short").exists() and not list(d.glob(".tmp.*"))

    actor = "担当|者\t\n\\"
    subprocess.run([cli, "call", state, key, actor, "pay", "127.0.0.1:9",
                    "POST", "/v1/pay"], input=b"dummy-new-arg\n", check=True)
    race = d / "race"
    procs = [subprocess.Popen([cli, "audit-export", source, key, race],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
             for source in (state, root / "state.orig")]
    results = [p.communicate(timeout=10)[0] for p in procs]
    assert sorted(p.returncode for p in procs) == [0, 1], results
    winner = results.index(b"ok\n")
    assert results[1-winner].splitlines()[-1] in (b"busy", b"already_exists")
    changed = original(state.read_bytes())[0]
    assert read_export(race.read_bytes()) == [changed, logs][winner]
    subprocess.check_call(export + [d / "special"])
    special = (d / "special").read_bytes()
    audit_show(cli, d / "special", changed)
    assert actor.encode() in special and read_export(special) == changed

    # 資格を実際に拘束した KENT2 でも、資格とそのハッシュは出力しない。
    reg, app = d / "new-reg", d / "new-app"
    for path in (reg, app):
        path.write_bytes(path.name.encode().ljust(32, b"-"))
        path.chmod(0o600)
    subprocess.check_call([cli, "rotate-credentials", state, key, root / "reg",
                           reg, root / "app", app, root / "sk"])
    subprocess.check_call(export + [d / "bound"])
    bound = (d / "bound").read_bytes()
    assert read_export(bound) == original(state.read_bytes())[0]
    for path in (reg, app, root / "reg", root / "app"):
        credential = path.read_bytes()
        assert credential not in bound and sha256(credential).digest() not in bound
