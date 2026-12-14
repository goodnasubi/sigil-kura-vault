"""K17a: 人間側 CLI の入力ファイルの閉じ方（symlink 拒否・鍵ファイル 0600 の強制）を実バイナリで確かめる。
引数: kura-cli のパス、（任意）kura-server のパス。ダミーの秘密だけを使う。"""
import hashlib
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

cli = sys.argv[1]
repo = Path(__file__).resolve().parent.parent


def run(args, stdin=b"", timeout=30):
    return subprocess.run([cli, *map(str, args)], input=stdin, capture_output=True, timeout=timeout)


def words(proc):
    assert proc.stderr == b"", proc
    return proc.stdout.decode().split("\n")[:-1]


def tree(folder):
    """ディレクトリ直下の全項目（symlink・FIFO を含む）の名前・種類・権限・内容。"""
    out = {}
    for p in sorted(folder.iterdir()):
        st = p.lstat()
        body = p.read_bytes() if stat.S_ISREG(st.st_mode) else (os.readlink(p) if stat.S_ISLNK(st.st_mode) else None)
        out[p.name] = (st.st_mode, body)
    return out


def reject(proc, reason):
    assert proc.returncode == 1, proc
    assert words(proc) == ["rejected", reason], proc


with TemporaryDirectory() as folder:
    d = Path(folder)
    work = d / "w"
    work.mkdir()
    state, key, other = work / "state", work / "kek", work / "other.kek"
    for p in (key, other):
        p.write_bytes(os.urandom(32))
        p.chmod(0o600)
    assert run(["init", state, key, 600]).stdout == b"ok\n"
    secret_value = "DUMMY-k17a-secret-0001"
    assert run(["put", state, key, "api/a"], stdin=(secret_value + "\n").encode()).stdout == b"ok\n"
    spec = "".join(f"{v}\n" for v in ["pay", 1, "127.0.0.1:9", "POST", "/v1/pay", "api/a", 5, "yes"])
    assert run(["register", state, key], stdin=spec.encode()).stdout == b"ok\n"
    assert words(run(["call", state, key, "agent1", "pay", "127.0.0.1:9", "POST", "/v1/pay"], stdin=b"x=1\n"))[0] == "ok"
    backup = work / "backup.bin"
    assert run(["backup", state, key, backup]).stdout == b"ok\n"

    # 0600 の鍵・通常ファイルでは従来どおり動く（正常系は変わらない）
    inventory = run(["inventory", state, key])
    assert words(inventory) == ["ok", "1", "api/a", "1", "pay", "1", "127.0.0.1:9", "POST", "/v1/pay", "api/a", "5", "yes"], inventory
    assert run(["backup-verify", backup, key]).stdout == b"ok\n"
    audit_before = run(["audit", state, key]).stdout

    needles = [secret_value.encode(), key.read_bytes(), other.read_bytes(), b"DUMMY-k17a"]
    needles += [hashlib.sha256(secret_value.encode()).hexdigest().encode(), hashlib.sha256(key.read_bytes()).hexdigest().encode()]

    # 鍵を引数に取る各コマンド（状態の読み書き・書き出し・検証・復元）。どれも (引数, 標準入力) を返す
    def commands(kek, state_arg=None, backup_arg=None):
        s = state_arg or state
        b = backup_arg or backup
        return {
            "requests": ([ "requests", s, kek], b""),
            "inventory": (["inventory", s, kek], b""),
            "status": (["status", s, kek, 1], b""),
            "audit": (["audit", s, kek], b""),
            "put": (["put", s, kek, "api/b"], b"DUMMY-k17a-other\n"),
            "register": (["register", s, kek], spec.replace("pay", "pay2", 1).encode()),
            "decide": (["decide", s, kek, 1, "allow", "alice"], b""),
            "backup": (["backup", s, kek, work / "out.bak"], b""),
            "audit-export": (["audit-export", s, kek, work / "out.aex"], b""),
            "pending-export": (["pending-export", s, kek, work / "out.pex"], b""),
            "backup-verify": (["backup-verify", b, kek], b""),
            "restore": (["restore", b, kek, work / "out.restored"], b""),
            "init": (["init", work / "newstate", kek, 600], b""),
        }

    def is_state_arg_symlink(name):
        return name not in ("backup-verify", "restore", "init")

    # 0600 以外の鍵ファイルは key_file_mode で拒否される（副作用・出力の漏れなし）
    for mode in (0o644, 0o640, 0o666, 0o400, 0o700, 0o620):
        bad = work / "bad.kek"
        bad.write_bytes(key.read_bytes())          # 内容は正しい鍵。権限だけが違う
        bad.chmod(mode)
        before = tree(work)
        for name, (args, stdin) in commands(bad).items():
            proc = run(args, stdin=stdin)
            reject(proc, "key_file_mode")
            assert all(n not in proc.stdout for n in needles), name
        assert tree(work) == before, oct(mode)      # 状態・バックアップ・ディレクトリは変わらない（復元先・出力先も無い）
        bad.unlink()
    assert run(["audit", state, key]).stdout == audit_before

    # 権限が正しくても、長さが違う・無い鍵は従来の bad_key_file のまま
    short = work / "short.kek"
    short.write_bytes(b"x" * 10)
    short.chmod(0o600)
    reject(run(["inventory", state, short]), "bad_key_file")
    reject(run(["inventory", state, work / "nokey"]), "bad_key_file")
    # 権限も長さも違う鍵は権限の理由（ファイルの中身を調べる前に拒否する）
    short.chmod(0o644)
    reject(run(["inventory", state, short]), "key_file_mode")
    short.unlink()

    # symlink の鍵・状態・バックアップは symlink_refused で拒否される（副作用なし）
    klink = work / "kek.link"
    klink.symlink_to(key)
    before = tree(work)
    for name, (args, stdin) in commands(klink).items():
        reject(run(args, stdin=stdin), "symlink_refused")
    assert tree(work) == before
    klink.unlink()
    before = tree(work)

    slink = work / "state.link"
    slink.symlink_to(state)
    for name, (args, stdin) in commands(key, state_arg=slink).items():
        if not is_state_arg_symlink(name):
            continue
        reject(run(args, stdin=stdin), "symlink_refused")
    slink.unlink()

    blink = work / "backup.link"
    blink.symlink_to(backup)
    for name in ("backup-verify", "restore"):
        args, stdin = commands(key, backup_arg=blink)[name]
        reject(run(args, stdin=stdin), "symlink_refused")
    assert not (work / "out.restored").exists()
    # 宙ぶらりんの symlink も同じ理由で拒否する（先が無くても追従しない）
    dangling = work / "dangling.link"
    dangling.symlink_to(work / "does-not-exist")
    reject(run(["backup-verify", dangling, key]), "symlink_refused")
    reject(run(["inventory", state, dangling]), "symlink_refused")
    blink.unlink()
    dangling.unlink()
    assert tree(work) == before

    # 通常ファイルでない鍵（ディレクトリ・FIFO）は bad_key_file。FIFO で待たされない
    kdir = work / "kek.dir"
    kdir.mkdir()
    reject(run(["inventory", state, kdir]), "bad_key_file")
    kdir.rmdir()
    fifo = work / "kek.fifo"
    os.mkfifo(fifo)
    reject(run(["inventory", state, fifo], timeout=10), "bad_key_file")
    fifo.unlink()

    # 親ディレクトリに検索権限（x）はあるが一覧の権限（r）が無く、末尾の種類を確かめられない入力は通さない
    # （検査済みとして素通りさせない）。root はディレクトリの権限を無視するため、非 root のときだけ確かめる
    if os.geteuid() != 0:
        nolist = d / "nolist"
        nolist.mkdir()
        (nolist / "k644").write_bytes(key.read_bytes())
        (nolist / "k644").chmod(0o644)
        (nolist / "k600").write_bytes(key.read_bytes())
        (nolist / "k600").chmod(0o600)
        (nolist / "klink").symlink_to(key)
        (nolist / "state").write_bytes(state.read_bytes())
        (nolist / "state.link").symlink_to(state)
        (nolist / "backup.bin").write_bytes(backup.read_bytes())
        (nolist / "backup.link").symlink_to(backup)
        nolist.chmod(0o300)
        try:
            before = tree(work)
            for kek in ("k644", "k600", "klink"):
                reject(run(["inventory", state, nolist / kek]), "input_dir_unreadable")
                reject(run(["backup-verify", backup, nolist / kek]), "input_dir_unreadable")
            for name in ("state", "state.link"):
                reject(run(["inventory", nolist / name, key]), "input_dir_unreadable")
            for name in ("backup.bin", "backup.link"):
                reject(run(["backup-verify", nolist / name, key]), "input_dir_unreadable")
                reject(run(["restore", nolist / name, key, work / "out.nolist"]), "input_dir_unreadable")
            assert tree(work) == before and not (work / "out.nolist").exists()
        finally:
            nolist.chmod(0o700)

    # 拒否のあとも状態・監査記録・バックアップは変わらず、正常系は従来どおり
    assert run(["audit", state, key]).stdout == audit_before
    assert run(["inventory", state, key]).stdout == inventory.stdout
    assert run(["backup-verify", backup, key]).stdout == b"ok\n"
    assert sorted(p.name for p in work.iterdir()) == sorted(["state", "kek", "other.kek", "backup.bin"] + [n for n in ("state.lock", ".state.lock") if (work / n).exists()]), sorted(p.name for p in work.iterdir())

    # 0600 の鍵なら復元・書き出しも従来どおり成功する
    assert run(["restore", backup, key, work / "restored"]).stdout == b"ok\n"
    assert run(["backup", state, key, work / "again.bak"]).stdout == b"ok\n"

    # エージェント経路（常駐サーバー・クライアント）には新しい経路が無い
    for source in ("server.sigil", "server_main.sigil", "client.sigil", "client_main.sigil"):
        text = (repo / "kura" / source).read_text(encoding="utf-8")
        assert not re.search(r"symlink_refused|key_file_mode|guard_args|guard_key|guard_input", text), source
print("K17a input hardening ok")
