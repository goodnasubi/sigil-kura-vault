"""K16a: 人間側 CLI の棚卸し表示（inventory）を、独立に作った期待値と実バイナリで突き合わせる。"""
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

cli = sys.argv[1]
server = sys.argv[2] if len(sys.argv) > 2 else None
repo = Path(__file__).resolve().parent.parent


def escaped(text):
    return quote(text, safe="".join(chr(c) for c in range(33, 127) if c != 37))


def run(args, stdin=b"", **kw):
    return subprocess.run([cli, *map(str, args)], input=stdin, capture_output=True, timeout=20, **kw)


def lines_of(items_secrets, items_ops):
    out = ["ok", len(items_secrets), *[escaped(n) for n in items_secrets], len(items_ops)]
    for name, version, host, method, path, secret, limit, approval in items_ops:
        out += [escaped(name), version, host, method, path, escaped(secret), limit, "yes" if approval else "no"]
    return "".join(f"{v}\n" for v in out).encode()


def inventory(state, key, expected):
    proc = run(["inventory", state, key])
    assert proc.returncode == 0 and proc.stderr == b"", proc
    assert proc.stdout == expected, (proc.stdout, expected)
    return proc.stdout


def reject(args, code, words):
    proc = run(args)
    assert proc.returncode == code and proc.stderr == b"", proc
    assert proc.stdout == "".join(w + "\n" for w in words).encode(), proc


def snapshot(folder):
    return {p.name: (p.read_bytes(), p.stat().st_mode) for p in sorted(folder.iterdir()) if p.is_file()}


with TemporaryDirectory() as folder:
    d = Path(folder)
    state, key, other = d / "state", d / "kek", d / "other.kek"
    for p in (key, other):
        p.write_bytes(os.urandom(32))
        p.chmod(0o600)
    assert run(["init", state, key, 600]).stdout == b"ok\n"

    # 0 件: 秘密なし・仕様なしでも正常に表示でき、状態・ディレクトリは変わらない
    before = snapshot(d)
    inventory(state, key, b"ok\n0\n0\n")
    assert snapshot(d) == before

    values = {}
    def put(name, value):
        values[name] = value
        assert run(["put", state, key, name], stdin=(value + "\n").encode()).stdout == b"ok\n"

    def register(spec):
        text = "".join(f"{v}\n" for v in spec)
        proc = run(["register", state, key], stdin=text.encode())
        assert proc.stdout == b"ok\n", proc

    odd = "we\nird\x01 名%\t\x1b[31m"
    long_name = "n" * 256
    put("api/a", "DUMMY-k16a-secret-A-0001")
    put(odd, "DUMMY-k16a-secret-B-0002")
    put("日本語の名前", "DUMMY-k16a-secret-C-0003")
    put(long_name, "DUMMY-k16a-secret-D-0004")
    ctl = "ctl\x01 名%\t\x1b[31m"
    put(ctl, "DUMMY-k16a-secret-E-0006")
    put("api/a", "DUMMY-k16a-secret-A-0005")  # 更新した秘密は 1 件のまま末尾へ移る
    secrets = [odd, "日本語の名前", long_name, ctl, "api/a"]
    specs = [
        ("pay", 1, "127.0.0.1:9", "POST", "/v1/pay", "api/a", 5, True),
        ("ping", 2, "127.0.0.1:9", "GET", "/v1/p%q", "日本語の名前", 7, False),
        ("名 前\t%", 3, "127.0.0.1:18080", "PUT", "/v1/x", ctl, 1, True),
    ]
    for name, version, host, method, path, secret, limit, approval in specs:
        register([name, version, host, method, path, secret, limit, "yes" if approval else "no"])
    # host・method・path の表示も符号化される（% を含む path）
    expected_specs = [(n, v, escaped(h), escaped(m), escaped(p), s, l, a) for n, v, h, m, p, s, l, a in specs]
    expected = lines_of(secrets, expected_specs)
    # 行数は予測できる: 2 + 件数 + 8 × 仕様数（符号化で改行・制御文字が行を分けない）
    assert expected.count(b"\n") == 3 + len(secrets) + 8 * len(specs)

    before = snapshot(d)
    audit_before = run(["audit", state, key]).stdout
    out = inventory(state, key, expected)
    assert out.count(b"\n") == 3 + len(secrets) + 8 * len(specs)
    assert snapshot(d) == before                      # 状態・鍵・ロックを含め、何も変わらない
    assert run(["audit", state, key]).stdout == audit_before
    assert not [p for p in d.iterdir() if p.name not in before]  # 新しいファイルを作らない

    # 値・資格・鍵・それらのハッシュが出力に現れない
    needles = [v.encode() for v in values.values()] + [b"DUMMY-k16a", key.read_bytes(), other.read_bytes()]
    needles += [hashlib.sha256(v.encode()).hexdigest().encode() for v in values.values()]
    needles += [hashlib.sha256(v.encode()).digest() for v in values.values()]
    assert all(n not in out for n in needles)
    assert not re.search(rb"[0-9a-f]{32}", out)
    assert all(0x20 <= b < 0x7F or b == 0x0A for b in out)  # 出力は印字可能な ASCII と改行だけ

    # 標準入力は読まない（閉じていても同じ）
    proc = subprocess.run([cli, "inventory", state, key], stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
    assert proc.stdout == out and proc.returncode == 0

    # 拒否: 部分的な表示を出さず、理由の語だけを返す
    reject(["inventory", state, other], 1, ["rejected", "bad_state_file"])
    reject(["inventory", d / "nothing", key], 1, ["rejected", "io"])
    short = d / "short.kek"
    short.write_bytes(b"x" * 10)
    short.chmod(0o600)
    reject(["inventory", state, short], 1, ["rejected", "bad_key_file"])
    reject(["inventory", state, d / "nokey"], 1, ["rejected", "bad_key_file"])
    image = bytearray(state.read_bytes())
    for pos in (len(image) // 2, len(image) - 1, 6):
        bad = d / "bad"
        mutated = bytearray(image)
        mutated[pos] ^= 0xFF
        bad.write_bytes(bytes(mutated))
        proc = run(["inventory", bad, key])
        assert proc.returncode == 1 and proc.stdout.startswith(b"rejected\n") and proc.stdout.count(b"\n") == 2, proc
    (d / "bad").write_bytes(image[:-4])
    proc = run(["inventory", d / "bad", key])
    assert proc.returncode == 1 and proc.stdout.startswith(b"rejected\n") and proc.stdout.count(b"\n") == 2, proc
    for args in ([], [state], [state, key, "extra"]):
        reject(["inventory", *args], 2, ["usage"])
    assert state.read_bytes() == bytes(image)

    # 常駐サーバーが状態を持っている間も読み取れる（読み取り専用でロックを取らない）
    if server:
        reg, app = d / "reg", d / "app"
        reg.write_bytes(b"dummy-k16a-reg-" + b"1" * 17)
        app.write_bytes(b"dummy-k16a-app-" + b"2" * 17)
        for p in (reg, app):
            p.chmod(0o600)
        srv = subprocess.Popen([server, state, key, reg, app, "127.0.0.1", "0"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            assert srv.stdout.readline() == b"listening\n"
            inventory(state, key, expected)
        finally:
            srv.terminate()
            srv.wait(timeout=10)

    # エージェント経路（常駐サーバー・クライアント）には棚卸しの経路が無い
    for source in ("server.sigil", "server_main.sigil", "client.sigil", "client_main.sigil"):
        text = (repo / "kura" / source).read_text(encoding="utf-8")
        assert not re.search(r"inventory|secret_names|op_specs|\.names\(", text), source
print("K16a inventory ok")
