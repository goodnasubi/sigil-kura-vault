"""K21a: 人間側 CLI の確認点ファイル入力（checkpoint verify・checkpoint issue の既存確認点照合・
restore --gate/--approval・rotate-signing-key --gate/--approval）の閉じ方を実バイナリで確かめる。
引数: kura-cli のパス。ダミーの秘密・鍵だけを使う。"""
import hashlib
import os
import re
import shutil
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
    state, key = work / "state", work / "kek"
    reg, app = work / "reg", work / "app"
    sk, newsk, pub = work / "sign.key", work / "new.key", work / "sign.pub"
    key.write_bytes(os.urandom(32))
    sk.write_bytes(os.urandom(32))
    newsk.write_bytes(os.urandom(32))
    reg.write_bytes(b"dummy-k21a-reg-" + b"1" * 17)
    app.write_bytes(b"dummy-k21a-app-" + b"2" * 17)
    for p in (key, sk, newsk, reg, app):
        p.chmod(0o600)
    secret_value = "DUMMY-k21a-secret-0001"
    assert run(["init", state, key, 600]).stdout == b"ok\n"
    assert run(["put", state, key, "api/a"], stdin=(secret_value + "\n").encode()).stdout == b"ok\n"
    spec = "".join(f"{v}\n" for v in ["pay", 1, "127.0.0.1:9", "POST", "/v1/pay", "api/a", 5, "yes"])
    assert run(["register", state, key], stdin=spec.encode()).stdout == b"ok\n"
    assert words(run(["call", state, key, "agent1", "pay", "127.0.0.1:9", "POST", "/v1/pay"], stdin=b"x=1\n"))[0] == "ok"
    assert run(["checkpoint", "pubkey", sk, pub]).stdout == b"ok\n"
    pub_bytes = pub.read_bytes()
    gate_cp, app_cp = work / "gate.cp", work / "approval.cp"
    assert run(["checkpoint", "issue", state, key, sk, "gate", gate_cp]).returncode == 0
    assert run(["checkpoint", "issue", state, key, sk, "approval", app_cp]).returncode == 0
    backup = work / "backup.bin"
    assert run(["backup", state, key, backup]).stdout == b"ok\n"

    needles = [secret_value.encode(), key.read_bytes(), sk.read_bytes(), newsk.read_bytes(), reg.read_bytes(), app.read_bytes(), b"DUMMY-k21a", gate_cp.read_bytes(), app_cp.read_bytes()]
    needles += [hashlib.sha256(x.read_bytes()).hexdigest().encode() for x in (key, reg, app)]

    # 確認点を読む人間側 CLI の経路（ADR 0016 の一覧）。各経路は (名前, コマンドの組み立て) で、確認点の位置に任意のパスを渡せる。
    # gate / approval の両方を別々に差し替えて確かめる。副作用の確認用に、出力先は毎回新しい名前にする。
    counter = [0]

    def fresh(prefix):
        counter[0] += 1
        return work / f"{prefix}.{counter[0]}"

    def verify(side):
        return lambda cp: ["checkpoint", "verify", state, key, pub, side, cp]

    def issue(side):
        return lambda cp: ["checkpoint", "issue", state, key, sk, side, cp]

    def restore(side):
        flag = "--gate" if side == "gate" else "--approval"
        other_flag = "--approval" if side == "gate" else "--gate"
        other_cp = app_cp if side == "gate" else gate_cp
        return lambda cp: ["restore", backup, key, fresh("out.restore"), "--pubkey", pub, flag, cp, other_flag, other_cp]

    def restore_other(side):
        """検査対象の確認点を 2 つ目の位置（--approval / --gate の後ろ）に置く: 引数の順序に依らず検査される。"""
        flag = "--gate" if side == "gate" else "--approval"
        other_flag = "--approval" if side == "gate" else "--gate"
        other_cp = app_cp if side == "gate" else gate_cp
        return lambda cp: ["restore", backup, key, fresh("out.restore2"), "--pubkey", pub, other_flag, other_cp, flag, cp]

    def rotate(side, creds=False):
        flag = "--gate" if side == "gate" else "--approval"
        head = ["rotate-signing-key", state, key, sk, newsk, fresh("new.pub")]
        if creds:
            head += [reg, app]
        return lambda cp: head + [flag, cp]

    def rotate_other(side):
        """反対側の確認点（実体の正しいもの）を先に置いて、検査対象を後ろに置く。"""
        flag = "--gate" if side == "gate" else "--approval"
        other_flag = "--approval" if side == "gate" else "--gate"
        other_cp = app_cp if side == "gate" else gate_cp
        return lambda cp: ["rotate-signing-key", state, key, sk, newsk, fresh("new.pub"), other_flag, other_cp, flag, cp]

    routes = {}
    for side in ("gate", "approval"):
        routes[f"checkpoint verify {side}"] = verify(side)
        routes[f"checkpoint issue {side}"] = issue(side)
        routes[f"restore {side}"] = restore(side)
        routes[f"restore {side} (2nd)"] = restore_other(side)
        routes[f"rotate-signing-key {side}"] = rotate(side)
        routes[f"rotate-signing-key {side} (creds)"] = rotate(side, creds=True)
        routes[f"rotate-signing-key {side} (2nd)"] = rotate_other(side)

    def check_all(cp_for, reason, strict_lock=True):
        """全経路で同じ理由で拒否され、前後で作業ディレクトリ全体（ロックファイル・書き出し先を含む）が変わらない。"""
        for name, build in routes.items():
            cp = cp_for(name)
            before = tree(work)
            proc = run(build(cp))
            reject(proc, reason, needles)
            assert tree(work) == before, (name, reason)

    def real_cp(name):
        return gate_cp if "gate" in name else app_cp

    # 実体の確認点の正常系は従来どおり（0600・0644・0666 のいずれでも読める: 権限は強制しない）
    for mode in (0o644, 0o666, 0o600):
        gate_cp.chmod(mode)
        app_cp.chmod(mode)
        assert words(run(verify("gate")(gate_cp)))[:2] == ["ok", "verified"]
        assert words(run(verify("approval")(app_cp)))[:2] == ["ok", "verified"]
        dest = work / f"restored-{mode:o}"
        assert run(["restore", backup, key, dest, "--pubkey", pub, "--gate", gate_cp, "--approval", app_cp]).stdout == b"ok\n"
        assert dest.exists()
    gate_cp.chmod(0o600)
    app_cp.chmod(0o600)

    # symlink の確認点（先が無いものを含む）: symlink_refused。全経路で、書き出し先・ロックファイルも含め何も変わらない
    links = {}
    for side, real in (("gate", gate_cp), ("approval", app_cp)):
        link = work / f"{side}.link"
        link.symlink_to(real)
        links[side] = link
    dangling = work / "cp.dangling"
    dangling.symlink_to(work / "does-not-exist")
    check_all(lambda name: links["gate" if "gate" in name else "approval"], "symlink_refused")
    check_all(lambda name: dangling, "symlink_refused")
    dangling.unlink()
    for link in links.values():
        link.unlink()

    # 既存のロックファイル（権限 0644）があっても、拒否では権限を変えない（issue は状態像用、restore は復元先用のロック）
    state_lock = work / ".state.lock"
    state_lock.write_bytes(b"")
    state_lock.chmod(0o644)
    restore_lock = work / ".out.pre.lock"
    restore_lock.write_bytes(b"")
    restore_lock.chmod(0o644)
    link = work / "pre.link"
    link.symlink_to(gate_cp)
    reject(run(issue("gate")(link)), "symlink_refused", needles)
    reject(run(["restore", backup, key, work / "out.pre", "--pubkey", pub, "--gate", link, "--approval", app_cp]), "symlink_refused", needles)
    assert stat.S_IMODE(state_lock.stat().st_mode) == 0o644 and stat.S_IMODE(restore_lock.stat().st_mode) == 0o644
    assert not (work / "out.pre").exists()
    link.unlink()
    state_lock.unlink()
    restore_lock.unlink()

    # 通常ファイルでない確認点（ディレクトリ・FIFO。FIFO の open では待たない）: bad_checkpoint_file
    cdir = work / "cp.dir"
    cdir.mkdir()
    check_all(lambda name: cdir, "bad_checkpoint_file")
    cdir.rmdir()
    fifo = work / "cp.fifo"
    os.mkfifo(fifo)
    for name, build in routes.items():
        before = tree(work)
        reject(run(build(fifo), timeout=10), "bad_checkpoint_file", needles)
        assert tree(work) == before, name
    fifo.unlink()

    # 存在しない確認点は従来どおり（ADR 0003・0012）: verify・restore・rotate-signing-key は missing_checkpoint、
    # checkpoint issue は初回の発行として成功する（既存確認点なし）
    missing = work / "cp.missing"
    # （この拒否は restore がロックを取ったあとの従来の順序のままなので、復元先用のロックファイルは残りうる。ロックを除いて比べる）
    def no_locks():
        return {k: v for k, v in tree(work).items() if not k.endswith(".lock")}

    for name, build in routes.items():
        if name.startswith("checkpoint issue"):
            continue
        before = no_locks()
        proc = run(build(missing))
        assert proc.returncode == 1 and words(proc) == ["rejected", "missing_checkpoint"], (name, proc)
        assert no_locks() == before, name
    for leftover in work.glob(".out.*.lock"):
        leftover.unlink()
    first = work / "first.cp"
    assert run(issue("gate")(first)).returncode == 0
    assert stat.S_IMODE(first.stat().st_mode) == 0o600
    assert words(run(verify("gate")(first)))[:2] == ["ok", "verified"]
    first.unlink()

    # 親ディレクトリを一覧できない確認点入力は通さない。root はディレクトリの権限を無視するため、非 root のときだけ確かめる
    if os.geteuid() != 0:
        nolist = d / "nolist"
        nolist.mkdir()
        shutil.copy(gate_cp, nolist / "cp644")
        (nolist / "cp644").chmod(0o644)
        (nolist / "cplink").symlink_to(gate_cp)
        (nolist / "cpnone").write_bytes(b"x")
        nolist.chmod(0o300)
        try:
            for leaf in ("cp644", "cplink", "cpnone"):
                check_all(lambda name: nolist / leaf, "input_dir_unreadable")
        finally:
            nolist.chmod(0o700)

    # 拒否のあとも状態・確認点・バックアップは変わらず、従来どおり成功する
    assert words(run(verify("gate")(gate_cp)))[:2] == ["ok", "verified"]
    assert words(run(verify("approval")(app_cp)))[:2] == ["ok", "verified"]
    assert run(["restore", backup, key, work / "final", "--pubkey", pub, "--gate", gate_cp, "--approval", app_cp]).stdout == b"ok\n"
    reissue = work / "reissue.cp"
    shutil.copy(gate_cp, reissue)
    reissue.chmod(0o600)
    assert run(issue("gate")(reissue)).returncode == 0                         # 既存確認点（実体）との照合を通る
    assert words(run(verify("gate")(reissue)))[:2] == ["ok", "verified"]

    # rotate-signing-key の正常系（実体の確認点の引き継ぎ）は従来どおり成功し、新公開鍵で検証できる。最後に行う（状態像を変えるため）
    newpub = work / "new-final.pub"
    assert run(["rotate-signing-key", state, key, sk, newsk, newpub, "--gate", gate_cp, "--approval", app_cp]).stdout == b"ok\n"
    assert newpub.exists() and newpub.read_bytes() != pub_bytes
    assert words(run(["checkpoint", "verify", state, key, newpub, "gate", gate_cp]))[:2] == ["ok", "verified"]
    # 承認側の確認点は、署名鍵の更新で承認の監査ログが 1 件伸びるため、更新後に既存点との連続性を照合して再発行する（ADR 0005）
    assert run(["checkpoint", "issue", state, key, newsk, "approval", app_cp]).returncode == 0
    assert words(run(["checkpoint", "verify", state, key, newpub, "approval", app_cp]))[:2] == ["ok", "verified"]

    # エージェント向けクライアント・常駐サーバーには足していない。クライアントの公開コマンドも変わらない
    for source in ("client.sigil", "client_main.sigil", "server.sigil", "server_main.sigil"):
        text = (repo / "kura" / source).read_text(encoding="utf-8")
        assert not re.search(r"guard_checkpoint|bad_checkpoint_file", text), source
    client = (repo / "kura" / "client.sigil").read_text(encoding="utf-8") + (repo / "kura" / "client_main.sigil").read_text(encoding="utf-8")
    assert sorted(set(re.findall(r'cmd == "([a-z-]+)"', client))) == ["audit", "call", "requests", "status"], client
print("K21a checkpoint input ok")
