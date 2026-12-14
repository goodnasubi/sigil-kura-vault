"""K16b: 人間側 CLI のバックアップ検証のみ（backup-verify）を、実バイナリで確かめる。
引数: kura-cli のパス、（任意）kura-server のパス。ダミーの秘密だけを使う。"""
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

cli = sys.argv[1]
server = sys.argv[2] if len(sys.argv) > 2 else None
repo = Path(__file__).resolve().parent.parent


def run(args, stdin=b""):
    return subprocess.run([cli, *map(str, args)], input=stdin, capture_output=True, timeout=30)


def words(proc):
    assert proc.stderr == b"", proc
    return proc.stdout.decode().split("\n")[:-1]


def snapshot(folder):
    return {p.name: (p.read_bytes(), p.stat().st_mode) for p in sorted(folder.iterdir()) if p.is_file() or p.is_symlink()}


def verify(backup, key):
    return run(["backup-verify", backup, key])


def reject(proc, reason):
    assert proc.returncode == 1, proc
    assert words(proc) == ["rejected", reason], proc


with TemporaryDirectory() as folder:
    d = Path(folder)
    state, key, other = d / "state", d / "kek", d / "other.kek"
    for p in (key, other):
        p.write_bytes(os.urandom(32))
        p.chmod(0o600)
    assert run(["init", state, key, 600]).stdout == b"ok\n"
    values = {"api/a": "DUMMY-k16b-secret-A-0001", "日本語の名前": "DUMMY-k16b-secret-B-0002"}
    for name, value in values.items():
        assert run(["put", state, key, name], stdin=(value + "\n").encode()).stdout == b"ok\n"
    spec = "".join(f"{v}\n" for v in ["pay", 1, "127.0.0.1:9", "POST", "/v1/pay", "api/a", 5, "yes"])
    assert run(["register", state, key], stdin=spec.encode()).stdout == b"ok\n"
    # 承認の監査ログと要求簿に記録を作る（連鎖の検証対象を空にしない）
    assert words(run(["call", state, key, "agent1", "pay", "127.0.0.1:9", "POST", "/v1/pay"], stdin=b"x=1\n"))[0] == "ok"
    assert words(run(["decide", state, key, 1, "allow", "alice"]))[0] == "ok"
    backup = d / "backup.bin"
    assert run(["backup", state, key, backup]).stdout == b"ok\n"
    image = backup.read_bytes()

    # 正しいバックアップ: 語 ok だけが返り、何も変わらない
    before = snapshot(d)
    audit_before = run(["audit", state, key]).stdout
    proc = verify(backup, key)
    assert proc.returncode == 0 and proc.stdout == b"ok\n" and proc.stderr == b"", proc
    assert snapshot(d) == before                         # 状態・鍵・バックアップ・ロックを含め、何も変わらない
    assert sorted(p.name for p in d.iterdir()) == sorted(before)   # 復元先・ロック・一時ファイルは作られない
    assert run(["audit", state, key]).stdout == audit_before        # 監査記録は増えない
    assert backup.read_bytes() == image

    # 出力は語だけ（値・資格・鍵・そのハッシュは出ない）
    needles = [v.encode() for v in values.values()] + [key.read_bytes(), other.read_bytes(), b"DUMMY-k16b"]
    needles += [hashlib.sha256(v.encode()).hexdigest().encode() for v in values.values()]
    assert all(n not in proc.stdout for n in needles)

    # 標準入力は読まない
    quiet = subprocess.run([cli, "backup-verify", backup, key], stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    assert quiet.stdout == b"ok\n" and quiet.returncode == 0

    # 鍵不一致 / 鍵ファイルの不正 / バックアップの不正は、区別できる語で拒否される
    reject(verify(backup, other), "key_mismatch")
    short = d / "short.kek"
    short.write_bytes(b"x" * 10)
    short.chmod(0o600)
    reject(verify(backup, short), "bad_key_file")
    reject(verify(backup, d / "nokey"), "bad_key_file")
    reject(verify(d / "nothing", key), "bad_backup_file")
    reject(verify(d, key), "bad_backup_file")
    empty = d / "empty.bin"
    empty.write_bytes(b"")
    reject(verify(empty, key), "bad_backup_file")
    bad = d / "bad.bin"
    for cut in (1, 5, 20, len(image) // 2, len(image) - 1):
        bad.write_bytes(image[:cut])
        reject(verify(bad, key), "bad_backup_file")      # 切り詰め
    bad.write_bytes(image + b"\x00")
    reject(verify(bad, key), "bad_backup_file")          # 余分な末尾
    mutated = bytearray(image)
    mutated[0] ^= 0xFF
    bad.write_bytes(bytes(mutated))
    reject(verify(bad, key), "bad_backup_file")          # 形式（先頭の識別子）
    # 保管庫の改変は鍵不一致と区別できず key_mismatch、監査ログの連鎖の改変は bad_backup_file
    mutated = bytearray(image)
    mutated[40] ^= 0xFF
    bad.write_bytes(bytes(mutated))
    reject(verify(bad, key), "key_mismatch")
    mutated = bytearray(image)
    mutated[len(image) - 2] ^= 0xFF
    bad.write_bytes(bytes(mutated))
    reject(verify(bad, key), "bad_backup_file")

    # 1 バイトずつ反転した像: 検証と復元の判定・理由が完全に一致する（既存の復元と食い違わない）
    for pos in range(len(image)):
        mutated = bytearray(image)
        mutated[pos] ^= 0xFF
        bad.write_bytes(bytes(mutated))
        got = verify(bad, key)
        rdir = d / "r"
        rdir.mkdir()
        want = run(["restore", bad, key, rdir / "out"])
        assert got.returncode == want.returncode, (pos, got, want)
        if want.returncode == 0:
            assert got.stdout == b"ok\n", pos
        else:
            assert got.stdout == want.stdout, (pos, got, want)
        for p in rdir.iterdir():
            p.unlink()
        rdir.rmdir()
    bad.unlink()
    assert backup.read_bytes() == image and all(snapshot(d)[n] == before[n] for n in before)  # 状態・鍵・バックアップは不変

    # 引数の過不足は使い方の誤り
    for args in ([], [backup], [backup, key, "extra"]):
        proc = run(["backup-verify", *args])
        assert proc.returncode == 2 and proc.stdout == b"usage\n" and proc.stderr == b"", proc

    # 常駐サーバーが稼働中でも検証できる（ロックを取らない）
    if server:
        reg, app = d / "reg", d / "app"
        reg.write_bytes(b"dummy-k16b-reg-" + b"1" * 17)
        app.write_bytes(b"dummy-k16b-app-" + b"2" * 17)
        for p in (reg, app):
            p.chmod(0o600)
        srv = subprocess.Popen([server, state, key, reg, app, "127.0.0.1", "0"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            assert srv.stdout.readline() == b"listening\n"
            assert verify(backup, key).stdout == b"ok\n"
        finally:
            srv.terminate()
            srv.wait(timeout=10)

    # エージェント経路（常駐サーバー・クライアント）には検証の経路が無い
    for source in ("server.sigil", "server_main.sigil", "client.sigil", "client_main.sigil"):
        text = (repo / "kura" / source).read_text(encoding="utf-8")
        assert not re.search(r"backup[-_]verify|backup_verify", text), source
print("K16b backup-verify ok")
