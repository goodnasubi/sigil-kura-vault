"""K19a: 人間側 CLI の公開鍵入力（checkpoint verify の公開鍵・restore --pubkey の公開鍵）の閉じ方を実バイナリで確かめる。
引数: kura-cli のパス。ダミーの秘密・鍵だけを使う。"""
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
    """ディレクトリ直下の全項目（symlink・FIFO・ロックファイルを含む）の名前・権限・内容。"""
    out = {}
    for p in sorted(folder.iterdir()):
        st = p.lstat()
        body = p.read_bytes() if stat.S_ISREG(st.st_mode) else (os.readlink(p) if stat.S_ISLNK(st.st_mode) else None)
        out[p.name] = (st.st_mode, body)
    return out


def reject(proc, reason, needles=()):
    assert proc.returncode == 1, proc
    assert words(proc) == ["rejected", reason], proc
    assert all(n not in proc.stdout + proc.stderr for n in needles), proc


with TemporaryDirectory() as folder:
    d = Path(folder)
    work = d / "w"
    work.mkdir()
    state, key, sk = work / "state", work / "kek", work / "sign.key"
    for p in (key, sk):
        p.write_bytes(os.urandom(32))
        p.chmod(0o600)
    secret_value = "DUMMY-k19a-secret-0001"
    assert run(["init", state, key, 600]).stdout == b"ok\n"
    assert run(["put", state, key, "api/a"], stdin=(secret_value + "\n").encode()).stdout == b"ok\n"
    spec = "".join(f"{v}\n" for v in ["pay", 1, "127.0.0.1:9", "POST", "/v1/pay", "api/a", 5, "yes"])
    assert run(["register", state, key], stdin=spec.encode()).stdout == b"ok\n"
    assert words(run(["call", state, key, "agent1", "pay", "127.0.0.1:9", "POST", "/v1/pay"], stdin=b"x=1\n"))[0] == "ok"

    pub = work / "sign.pub"
    assert run(["checkpoint", "pubkey", sk, pub]).stdout == b"ok\n"
    pub_bytes = pub.read_bytes()
    assert len(pub_bytes) == 65
    gate_cp, app_cp = work / "gate.cp", work / "approval.cp"
    assert run(["checkpoint", "issue", state, key, sk, "gate", gate_cp]).returncode == 0
    assert run(["checkpoint", "issue", state, key, sk, "approval", app_cp]).returncode == 0
    backup = work / "backup.bin"
    assert run(["backup", state, key, backup]).stdout == b"ok\n"

    needles = [secret_value.encode(), key.read_bytes(), sk.read_bytes(), b"DUMMY-k19a", hashlib.sha256(key.read_bytes()).hexdigest().encode()]

    def verify(pubarg, side="gate", cp=None):
        return run(["checkpoint", "verify", state, key, pubarg, side, cp or (gate_cp if side == "gate" else app_cp)])

    def restore(pubarg, dest):
        return run(["restore", backup, key, dest, "--pubkey", pubarg, "--gate", gate_cp, "--approval", app_cp])

    def both(pubarg, dest, reason, strict=True):
        """strict: 入口で拒否する理由（symlink_refused・input_dir_unreadable）。ロックファイルも含めて前後で変わらない。
        そうでない従来の bad_pubkey_file は、存在しない・不正な鍵で restore がロックを取ったあとに拒否する経路があるため、ロックファイルを除いて比べる。"""
        def snap():
            return {k: v for k, v in tree(work).items() if strict or not k.endswith(".lock")}
        before = snap()
        reject(verify(pubarg), reason, needles)
        reject(verify(pubarg, "approval"), reason, needles)
        reject(restore(pubarg, dest), reason, needles)
        assert not dest.exists()
        assert snap() == before          # 状態・バックアップ・確認点が前後で変わらない

    # 正常系: 0600・0644・0666 のいずれの権限の公開鍵でも従来どおり検証・復元できる（権限は強制しない）
    for mode in (0o644, 0o600, 0o666):
        pub.chmod(mode)
        ok = verify(pub)
        assert words(ok)[:2] == ["ok", "verified"], ok
        assert words(verify(pub, "approval"))[:2] == ["ok", "verified"]
        dest = work / f"restored-{mode:o}"
        assert run(["restore", backup, key, dest, "--pubkey", pub, "--gate", gate_cp, "--approval", app_cp]).stdout == b"ok\n"
        assert dest.exists()
    pub.chmod(0o644)

    # symlink の公開鍵（先が無いものを含む）: symlink_refused。復元先もロックも作られない
    plink = work / "pub.link"
    plink.symlink_to(pub)
    both(plink, work / "out.link", "symlink_refused")
    plink.unlink()
    dangling = work / "pub.dangling"
    dangling.symlink_to(work / "does-not-exist")
    both(dangling, work / "out.dangling", "symlink_refused")
    dangling.unlink()

    # 既存のロックファイル（権限 0644）があっても、拒否では権限を変えない
    lock = work / ".out.lock.lock"
    lock.write_bytes(b"")
    lock.chmod(0o644)
    plink.symlink_to(pub)
    reject(restore(plink, work / "out.lock"), "symlink_refused", needles)
    assert not (work / "out.lock").exists() and stat.S_IMODE(lock.stat().st_mode) == 0o644
    plink.unlink()
    lock.unlink()

    # 従来どおり bad_pubkey_file: 存在しない・ディレクトリ・FIFO（待たされない）・65 バイト以外・65 バイトだが P-256 公開鍵でない
    both(work / "nopub", work / "out.none", "bad_pubkey_file", strict=False)
    pdir = work / "pub.dir"
    pdir.mkdir()
    both(pdir, work / "out.dir", "bad_pubkey_file", strict=False)
    pdir.rmdir()
    fifo = work / "pub.fifo"
    os.mkfifo(fifo)
    reject(verify(fifo), "bad_pubkey_file", needles)
    assert words(subprocess.run([cli, "restore", str(backup), str(key), str(work / "out.fifo"), "--pubkey", str(fifo), "--gate", str(gate_cp), "--approval", str(app_cp)], capture_output=True, timeout=10)) == ["rejected", "bad_pubkey_file"]
    fifo.unlink()
    for name, body in (("short", pub_bytes[:64]), ("long", pub_bytes + b"x"), ("empty", b""), ("badpoint", b"\x04" + b"\x01" * 64)):
        f = work / f"pub.{name}"
        f.write_bytes(body)
        both(f, work / f"out.{name}", "bad_pubkey_file", strict=False)
        f.unlink()
    assert not (work / "out.fifo").exists()

    # 親ディレクトリを一覧できない公開鍵入力は通さない。root はディレクトリの権限を無視するため、非 root のときだけ確かめる
    if os.geteuid() != 0:
        nolist = d / "nolist"
        nolist.mkdir()
        (nolist / "pub644").write_bytes(pub_bytes)
        (nolist / "pub644").chmod(0o644)
        (nolist / "publink").symlink_to(pub)
        (nolist / "pubnone").write_bytes(b"x")
        nolist.chmod(0o300)
        try:
            for name in ("pub644", "publink", "pubnone"):
                both(nolist / name, work / f"out.nolist-{name}", "input_dir_unreadable")
        finally:
            nolist.chmod(0o700)

    # 拒否のあとも従来どおり成功する（状態・確認点は変わっていない）
    assert words(verify(pub))[:2] == ["ok", "verified"]
    assert run(["restore", backup, key, work / "final", "--pubkey", pub, "--gate", gate_cp, "--approval", app_cp]).stdout == b"ok\n"

    # 公開鍵の書き出し経路（checkpoint pubkey）は従来どおり: 既存の出力先は上書きせず、0600 で書き出す
    fresh = work / "fresh.pub"
    assert run(["checkpoint", "pubkey", sk, fresh]).stdout == b"ok\n"
    assert stat.S_IMODE(fresh.stat().st_mode) == 0o600 and fresh.read_bytes() == pub_bytes

    # エージェント向けクライアント・常駐サーバーには足していない。クライアントの公開コマンドも変わらない
    for source in ("client.sigil", "client_main.sigil", "server.sigil", "server_main.sigil"):
        text = (repo / "kura" / source).read_text(encoding="utf-8")
        assert not re.search(r"guard_pubkey|bad_pubkey_file", text), source
    client = (repo / "kura" / "client.sigil").read_text(encoding="utf-8") + (repo / "kura" / "client_main.sigil").read_text(encoding="utf-8")
    assert sorted(set(re.findall(r'cmd == "([a-z-]+)"', client))) == ["audit", "call", "requests", "status"], client
print("K19a pubkey input ok")
