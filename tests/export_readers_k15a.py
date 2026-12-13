"""K13a・K14a の実際の書き出しと独立に復元した元の記録で CLI を検査する。"""
import io
import os
import subprocess
from hashlib import sha256
from urllib.parse import quote


def show(cli, command, path, expected, reason=None):
    before = path.read_bytes() if path.is_file() else None
    proc = subprocess.run([cli, command, path], stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=10)
    assert proc.returncode == (1 if reason else 0) and not proc.stderr, proc
    lines = ["rejected", reason] if reason else expected
    assert proc.stdout == "".join(f"{v}\n" for v in lines).encode(), proc
    if before is not None:
        assert path.read_bytes() == before
    return proc.stdout


def invalid(cli, command, path, cases):
    data = path.read_bytes()
    bad = path.with_suffix(".invalid")
    for content, reason in [
        (data[:4] + b"2" + data[5:], "unknown_export"),
        (data[:-1], "bad_export"),
        (data + b"x", "bad_export"),
        (data[:5] + b"\xff" * 4 + data[9:], "bad_export"),
        *cases,
    ]:
        bad.write_bytes(content)
        show(cli, command, bad, [], reason)
    for args in ([], [path, path]):
        proc = subprocess.run([cli, command, *args], capture_output=True, timeout=10)
        assert (proc.returncode, proc.stdout, proc.stderr) == (2, b"usage\n", b""), proc
    missing = path.with_suffix(".missing")
    show(cli, command, missing, [], "bad_export_file")
    assert not missing.exists()
    link = path.with_suffix(".link")
    link.symlink_to(path)
    show(cli, command, link, [], "bad_export_file")
    assert link.is_symlink()
    fifo = path.with_suffix(".fifo")
    os.mkfifo(fifo)
    show(cli, command, fifo, [], "bad_export_file")
    show(cli, command, path.parent, [], "bad_export_file")


def escaped(text):
    return quote(text, safe="".join(chr(c) for c in range(33, 127) if c != 37))


def pending_show(cli, path, rows, expired=False):
    lines = [len(rows)]
    for rid, actor, op, version, status, expiry in rows:
        lines.extend([rid, escaped(actor), escaped(op), version, status.decode(), expiry,
                      "expired" if expired else "unexpired"])
    return show(cli, "pending-show", path, lines)


def audit_show(cli, path, logs):
    gate, approval = (int.from_bytes(log[:4], "big") for log in logs)
    return show(cli, "audit-show", path, ["gate", gate, "intact", "approval", approval, "intact"])


def audit_invalid(cli, path, logs):
    data = path.read_bytes()
    cases = [(b"KEXP1" + logs[0] + bytes(4) + logs[1][4:], "bad_export")]
    # 最後の記録を組み直し、ハッシュが合っていても各欄・連番・直前値を検査することを確かめる。
    stream = io.BytesIO(logs[1])
    for _ in range(int.from_bytes(stream.read(4), "big")):
        fields = [stream.read(int.from_bytes(stream.read(4), "big")) for _ in range(8)]

    def pack(parts):
        return b"".join(len(p).to_bytes(4, "big") + p for p in parts)

    prefix = data[:-len(pack(fields))]
    for index, value, reason in [
        (0, bytes(4), "broken_chain"), (6, bytes(32), "broken_chain"),
        (1, b"x" * 257, "bad_export"), (2, b"\xff", "bad_export"),
        (3, bytes(3), "bad_export"), (4, b"", "bad_export"),
        (5, bytes(31), "bad_export"), (6, bytes(33), "bad_export"),
    ]:
        parts = fields[:7]
        parts[index] = value
        digest = sha256(b"kura-audit-v1:" + pack(parts)).digest()
        cases.append((prefix + pack(parts + [digest]), reason))
    for pos in (5 + len(logs[0]) - 1, len(data) - 1):
        cases.append((data[:pos] + bytes([data[pos] ^ 1]) + data[pos+1:], "broken_chain"))
    invalid(cli, "audit-show", path, cases)
