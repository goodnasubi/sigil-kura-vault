"""K12a のダミー状態像で KPEN1 と要求簿を独立に読み比べる。"""
from export_readers_k15a import pending_show, invalid

import io
import os
import resource
import signal
import subprocess
import sys
import time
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
    s = io.BytesIO(data)
    assert take(s, 5) == b"KPEN1"
    rows = []
    for _ in range(number(s)):
        rid, actor, op = number(s), field(s).decode(), field(s).decode()
        version, status, expiry = number(s), take(s, 7), take(s, 8)
        assert actor and op and status == b"pending"
        rows.append((rid, actor, op, version, status, int.from_bytes(expiry, "big")))
    assert not s.read()
    return rows


def original(state):
    s = io.BytesIO(state)
    assert take(s, 5) in (b"KENT1", b"KENT2")
    _, _, _, book, queue = [field(s) for _ in range(5)]
    assert book[:9] == b"KAPB1" + (1).to_bytes(4, "big")
    token_hash = field(io.BytesIO(book[9:]))
    assert len(token_hash) == 32 and queue.startswith(b"KREQ1")
    q = io.BytesIO(queue[13:])
    rows = []
    for _ in range(number(q)):
        rid, actor, op, version, _, expiry, status, _ = [field(q) for _ in range(8)]
        if status == b"\x00":
            rows.append((int.from_bytes(rid, "big"), actor.decode(), op.decode(),
                         int.from_bytes(version, "big"), b"pending", int.from_bytes(expiry, "big")))
    assert not q.read()
    return rows, token_hash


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
    export = [cli, "pending-export", state, key]

    def reject(args, reasons, **kwargs):
        proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=10, **kwargs)
        assert proc.returncode > 0 and proc.stdout.splitlines()[-1] in reasons, proc

    def verify(points):
        for side in ("gate", "approval"):
            subprocess.check_call([cli, "checkpoint", "verify", state, key,
                                   root / "pub", side, points / (side + ".cp")])

    before = state.read_bytes()
    verify(root)
    empty = d / "empty"
    subprocess.check_call(export + [empty])
    pending_show(cli, empty, [])
    assert read_export(empty.read_bytes()) == original(before)[0] == []
    assert state.read_bytes() == before
    verify(root)

    for actor in ("担当|者\t\n\\", "agent-3"):
        subprocess.run([cli, "call", state, key, actor, "pay", "127.0.0.1:9",
                        "POST", "/v1/pay"], input=b"dummy-new-arg\n", check=True)
    reg, app = d / "new-reg", d / "new-app"
    for path in (reg, app):
        path.write_bytes(path.name.encode().ljust(32, b"-"))
        path.chmod(0o600)
    subprocess.check_call([cli, "rotate-credentials", state, key, root / "reg",
                           reg, root / "app", app, root / "sk"])
    for side in ("gate", "approval"):
        subprocess.check_call([cli, "checkpoint", "issue", state, key, root / "sk",
                               side, d / (side + ".cp"), reg, app])
    verify(d)
    before = state.read_bytes()
    rows, token_hash = original(before)
    assert len(rows) == 2
    assert subprocess.check_output(export + [out]) == b"ok\n"
    assert out.stat().st_mode & 0o777 == 0o600
    data = out.read_bytes()
    assert read_export(data) == rows
    shown = pending_show(cli, out, rows)
    invalid(cli, "pending-show", out, [
        (bad, "bad_export") for bad in (
            data[:13] + bytes(4) + data[17:],
            data[:17] + b"\xff" + data[18:],
            data.replace(b"pending", b"xending", 1),
            data[:-8] + b"\x80" + data[-7:],
            data[:13]
            + (257).to_bytes(4, "big") + b"x" * 257 + data[17+len(rows[0][1].encode()):],
        )
    ])
    assert state.read_bytes() == before
    verify(d)
    for secret in [b"dummy-k12a-bin-secret-VAL", b"dummy-k12a-bin-arg1", b"dummy-new-arg",
                   token_hash, reg.read_bytes(), app.read_bytes(),
                   *((root / f).read_bytes() for f in ("reg", "app", "kek", "sk"))]:
        assert secret not in data + shown and sha256(secret).digest() not in data + shown
    assert all(sha256(shown[i:i+32]).digest() != token_hash for i in range(len(shown)-31))
    assert all(sha256(data[i:i+32]).digest() != token_hash for i in range(len(data)-31))

    for bad in (b"KPEN2" + data[5:], data[:-1], data + b"x", data[:13] + bytes(4) + data[17:],
                data.replace(b"pending", b"allowed"), data[:17] + b"\xff" + data[18:]):
        try:
            read_export(bad)
        except (AssertionError, UnicodeDecodeError):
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

    reject(export + [d / "short"], (b"io",), preexec_fn=limit_write)
    assert not (d / "short").exists() and not list(d.glob(".tmp.*"))
    race = d / "race"
    procs = [subprocess.Popen([cli, "pending-export", source, key, race],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
             for source in (state, root / "state.orig")]
    results = [p.communicate(timeout=10)[0] for p in procs]
    assert sorted(p.returncode for p in procs) == [0, 1], results
    winner = results.index(b"ok\n")
    assert results[1-winner].splitlines()[-1] in (b"busy", b"already_exists")
    assert read_export(race.read_bytes()) == [rows, []][winner]

    # 期限が過ぎても要求簿が pending のままなら対象。
    short = d / "ttl1"
    subprocess.check_call([cli, "init", short, key, "1"])
    subprocess.run([cli, "put", short, key, "api/demo"], input=b"dummy-secret\n", check=True)
    subprocess.run([cli, "register", short, key], check=True,
                   input=b"pay\n1\n127.0.0.1:9\nPOST\n/v1/pay\napi/demo\n5\nyes\n")
    subprocess.run([cli, "call", short, key, "agent", "pay", "127.0.0.1:9",
                    "POST", "/v1/pay"], input=b"dummy-arg\n", check=True)
    time.sleep(1.1)
    now = int(time.time())
    subprocess.check_call([cli, "pending-export", short, key, d / "expired"])
    expired, = read_export((d / "expired").read_bytes())
    assert expired[:5] == (1, "agent", "pay", 1, b"pending") and expired[5] <= now
    pending_show(cli, d / "expired", [expired], expired=True)
