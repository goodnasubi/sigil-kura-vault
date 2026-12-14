"""K23b: 旧鍵・新鍵・署名鍵（旧・新）ファイル入力の失敗理由の切り分け（ADR 0018）を実バイナリで確かめる。
対象経路: rotate-kek（旧鍵・新鍵・省略可の署名鍵）・rotate-credentials（省略可の署名鍵）・checkpoint pubkey・checkpoint issue・rotate-signing-key（旧・新署名鍵）。
引数: kura-cli のパス。ダミーの鍵だけを使う。一覧できない親・所有者にも読めない権限の試験は、root がディレクトリ・ファイルの権限を無視するため非 root のときだけ行う
（root 実行ではスキップする。全量の非 root 実行は CI の必須チェックで担保する）。"""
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
NON_ROOT = os.geteuid() != 0


def run_cli(args, stdin=b"", timeout=30):
    return subprocess.run([cli, *map(str, args)], input=stdin, capture_output=True, timeout=timeout)


def cli_result(args, timeout=30):
    p = run_cli(args, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def tree(folder):
    """ディレクトリ直下の全項目（symlink・FIFO・ロックファイルを含む）の名前・権限・内容。"""
    out = {}
    for p in sorted(folder.iterdir()):
        st = p.lstat()
        try:
            body = p.read_bytes() if stat.S_ISREG(st.st_mode) else (os.readlink(p) if stat.S_ISLNK(st.st_mode) else None)
        except PermissionError:
            body = "unreadable"
        out[p.name] = (st.st_mode, body)
    return out


with TemporaryDirectory() as folder:
    d = Path(folder)
    work = d / "w"
    work.mkdir()
    state, key, newkey = work / "state", work / "kek", work / "new.kek"
    reg, app, reg2, app2 = work / "reg", work / "app", work / "reg2", work / "app2"
    sk, newsk = work / "sign.key", work / "new.sign.key"
    secret_value = "DUMMY-k23b-secret-0001"
    for p in (key, newkey, sk, newsk):
        p.write_bytes(os.urandom(32))
    reg.write_bytes(b"dummy-k23b-reg-" + b"1" * 17)
    app.write_bytes(b"dummy-k23b-app-" + b"2" * 17)
    reg2.write_bytes(b"dummy-k23b-reg2" + b"3" * 17)
    app2.write_bytes(b"dummy-k23b-app2" + b"4" * 17)
    for p in (key, newkey, sk, newsk, reg, app, reg2, app2):
        p.chmod(0o600)
    assert run_cli(["init", state, key, 600]).stdout == b"ok\n"
    assert run_cli(["put", state, key, "api/a"], stdin=(secret_value + "\n").encode()).stdout == b"ok\n"

    needles = [secret_value.encode(), b"DUMMY-k23b"]
    files = (key, newkey, sk, newsk, reg, app, reg2, app2)
    needles += [x.read_bytes() for x in files]
    needles += [hashlib.sha256(x.read_bytes()).hexdigest().encode() for x in files]

    counter = [0]

    def fresh(prefix):
        counter[0] += 1
        return work / f"{prefix}.{counter[0]}"

    # 経路: (表示名, 組み立て関数(差し替える鍵のパス), 役割別の従来の語, 署名鍵か)。差し替えない側は正しい鍵のまま。
    routes = [
        ("rotate-kek 旧鍵", lambda p: ["rotate-kek", state, p, newkey], "bad_old_key_file", False),
        ("rotate-kek 新鍵", lambda p: ["rotate-kek", state, key, p], "bad_new_key_file", False),
        ("rotate-kek 署名鍵", lambda p: ["rotate-kek", state, key, newkey, reg, app, p], "bad_signing_key_file", True),
        ("rotate-credentials 署名鍵", lambda p: ["rotate-credentials", state, key, reg, reg2, app, app2, p], "bad_signing_key_file", True),
        ("checkpoint pubkey 署名鍵", lambda p: ["checkpoint", "pubkey", p, fresh("out.pub")], "bad_signing_key_file", True),
        ("checkpoint issue 署名鍵", lambda p: ["checkpoint", "issue", state, key, p, "gate", fresh("out.cp")], "bad_signing_key_file", True),
        ("rotate-signing-key 旧署名鍵", lambda p: ["rotate-signing-key", state, key, p, newsk, fresh("out.pub")], "bad_old_signing_key_file", True),
        ("rotate-signing-key 新署名鍵", lambda p: ["rotate-signing-key", state, key, sk, p, fresh("out.pub")], "bad_new_signing_key_file", True),
    ]

    def check_all(path, expected, signing_only=False, timeout=30):
        """全経路で期待した語（expected が None なら経路ごとの役割別の従来の語）で拒否され、
        前後で作業ディレクトリ全体（ロックファイル・書き出し先を含む）が変わらず、値・ハッシュ・パスが出ない。"""
        for name, build, word, is_signing in routes:
            if signing_only and not is_signing:
                continue
            reason = word if expected is None else expected
            before = tree(work)
            code, out, err = cli_result(build(path), timeout=timeout)
            assert code == 1 and out == f"rejected\n{reason}\n".encode() and err == b"", (name, reason, code, out, err)
            assert all(n not in out and n not in err and str(path).encode() not in out + err for n in needles), name
            assert tree(work) == before, (name, reason)

    bad = work / "key.bad"

    def make(content, mode=0o600):
        if bad.is_symlink() or bad.exists():
            bad.unlink()
        bad.write_bytes(content)
        bad.chmod(mode)
        return bad

    valid = key.read_bytes()
    # 1. 権限が 0600 でない鍵（長さ・内容は正しい）: key_file_mode（全経路）
    for mode in (0o644, 0o640, 0o666, 0o400, 0o700, 0o620):
        make(valid, mode)
        check_all(bad, "key_file_mode")
    # 2. 長さが違う・空（権限は正しい）: 役割別の従来の語
    for n in (0, 1, 31, 33, 64):
        make(b"x" * n)
        check_all(bad, None)
    # 3. 権限と長さがともに違うときは権限の理由が優先される
    for n, mode in ((31, 0o644), (0, 0o666), (33, 0o400)):
        make(b"y" * n, mode)
        check_all(bad, "key_file_mode")
    # 4. 存在しない: 役割別の従来の語
    bad.unlink()
    check_all(bad, None)
    # 5. symlink（実体は正しい鍵・先が無い symlink・権限や長さが違う先）は symlink_refused。symlink が優先される
    bad.symlink_to(key)
    check_all(bad, "symlink_refused")
    bad.unlink()
    bad.symlink_to(work / "does-not-exist")
    check_all(bad, "symlink_refused")
    bad.unlink()
    short_target = work / "short.target"
    short_target.write_bytes(b"z" * 5)
    short_target.chmod(0o644)
    bad.symlink_to(short_target)
    check_all(bad, "symlink_refused")
    bad.unlink()
    short_target.unlink()
    # 6. ディレクトリ（権限 0700 でも 0755 でも）: 通常ファイルでないので役割別の従来の語（権限の理由より優先）
    for mode in (0o755, 0o700):
        bad.mkdir()
        bad.chmod(mode)
        check_all(bad, None)
        bad.rmdir()
    # 7. FIFO（open で待たない）: 役割別の従来の語
    os.mkfifo(bad)
    check_all(bad, None, timeout=10)
    bad.unlink()
    # 8. 署名鍵の値が P-256 の範囲外（長さ・権限は正しい）: 役割別の従来の語
    for value in (b"\x00" * 32, b"\xff" * 32):
        make(value)
        check_all(bad, None, signing_only=True)
    # 範囲外でも権限が違えば権限の理由（優先順: 権限 → 値の範囲外）
    make(b"\xff" * 32, 0o644)
    check_all(bad, "key_file_mode", signing_only=True)
    # 9. 既存のロックファイル（権限 0644）は、拒否では権限も内容も変えない
    lock = work / ".state.lock"
    lock.write_bytes(b"")
    lock.chmod(0o644)
    make(valid, 0o644)
    check_all(bad, "key_file_mode")
    assert stat.S_IMODE(lock.stat().st_mode) == 0o644 and lock.read_bytes() == b""
    lock.unlink()
    bad.unlink()

    # 10. 非 root のみ: 親ディレクトリを一覧できない鍵（検索権限があって読める配置・symlink・存在しない場合も含む）は input_dir_unreadable。
    #     所有者にも読めない権限（0200・0000）の鍵は開けないので、権限の理由ではなく役割別の従来の語（ADR 0018 決定 4・ADR 0015・0017 と同じ例外）
    if NON_ROOT:
        nolist = d / "nolist"
        nolist.mkdir()
        shutil.copy(key, nolist / "ok600")        # 従来は読めた配置（鍵は正しい 0600・32 バイト）
        (nolist / "ok600").chmod(0o600)
        shutil.copy(key, nolist / "m644")
        (nolist / "m644").chmod(0o644)
        (nolist / "link").symlink_to(key)
        (nolist / "short").write_bytes(b"s")
        (nolist / "short").chmod(0o600)
        nolist.chmod(0o300)
        try:
            for leaf in ("ok600", "m644", "link", "short", "absent"):
                check_all(nolist / leaf, "input_dir_unreadable")
        finally:
            nolist.chmod(0o700)
        for mode in (0o200, 0o000):
            make(valid, mode)
            check_all(bad, None)
        bad.chmod(0o600)
        bad.unlink()

    # 11. 引数の別名の検査・値の組合せの検査の語は変えない（旧鍵のパスが状態像と同じなど）
    for alias in (state,):
        before = tree(work)
        code, out, err = cli_result(["rotate-kek", state, alias, newkey])
        assert (code, out, err) == (1, b"rejected\nbad_old_key_file\n", b""), (code, out, err)
        assert tree(work) == before
    before = tree(work)
    code, out, err = cli_result(["rotate-kek", state, key, key])
    assert (code, out, err) == (1, b"rejected\nsame_key\n", b""), (code, out, err)
    assert tree(work) == before

    # 12. 複数の入力が同時に不正なときは、各経路の現状の検査順で最初の失敗の語だけを返す
    link = work / "k.link"
    short = work / "k.short"
    short.write_bytes(b"k" * 7)
    short.chmod(0o600)
    pubmode = work / "k.pubmode"
    pubmode.write_bytes(os.urandom(32))
    pubmode.chmod(0o644)

    def expect(args, word):
        before = tree(work)
        code, out, err = cli_result(args)
        assert (code, out, err) == (1, f"rejected\n{word}\n".encode(), b""), (args, code, out, err)
        assert tree(work) == before, args

    link.symlink_to(key)
    # rotate-kek: 旧鍵 → 新鍵 → 資格 → 署名鍵
    expect(["rotate-kek", state, short, link], "bad_old_key_file")                       # 旧鍵が長さ違い、新鍵が symlink → 旧鍵の語が先
    expect(["rotate-kek", state, link, short], "symlink_refused")                         # 旧鍵が symlink → 先
    expect(["rotate-kek", state, key, link], "symlink_refused")
    expect(["rotate-kek", state, key, newkey, short, app, link], "bad_registration_file")  # 資格（長さ違い）が署名鍵（symlink）より先
    expect(["rotate-kek", state, key, newkey, reg, app, link], "symlink_refused")
    # rotate-signing-key: 旧署名鍵 → 新署名鍵 → 鍵（KEK）→ 資格
    expect(["rotate-signing-key", state, key, short, link, fresh("out.pub")], "bad_old_signing_key_file")
    expect(["rotate-signing-key", state, key, link, short, fresh("out.pub")], "symlink_refused")
    expect(["rotate-signing-key", state, short, sk, newsk, fresh("out.pub")], "bad_key_file")  # 署名鍵が正しく鍵（KEK）が長さ違い
    expect(["rotate-signing-key", state, key, sk, newsk, fresh("out.pub"), short, app], "bad_registration_file")
    # checkpoint issue: 署名鍵 → 鍵（KEK）→ 資格
    expect(["checkpoint", "issue", state, short, link, "gate", fresh("out.cp"), short, app], "symlink_refused")
    expect(["checkpoint", "issue", state, short, sk, "gate", fresh("out.cp"), short, app], "bad_key_file")
    expect(["checkpoint", "issue", state, key, sk, "gate", fresh("out.cp"), short, app], "bad_registration_file")
    # rotate-credentials: 資格 4 つ → 鍵（KEK）→ 署名鍵
    expect(["rotate-credentials", state, key, short, reg2, app, app2, link], "bad_old_registration_file")
    expect(["rotate-credentials", state, short, reg, reg2, app, app2, link], "bad_key_file")
    expect(["rotate-credentials", state, key, reg, reg2, app, app2, link], "symlink_refused")
    link.unlink()
    short.unlink()
    pubmode.unlink()

    # 13. 拒否の後も、受け入れる鍵の正常系は変わらない（通常ファイル・0600・32 バイト）
    assert run_cli(["rotate-credentials", state, key, reg, reg2, app, app2]).stdout == b"ok\n"
    assert run_cli(["rotate-credentials", state, key, reg2, reg, app2, app]).stdout == b"ok\n"
    assert run_cli(["rotate-credentials", state, key, reg, reg2, app, app2, sk]).stdout == b"ok\n"      # 省略可の署名鍵つき
    assert run_cli(["rotate-credentials", state, key, reg2, reg, app2, app, sk]).stdout == b"ok\n"
    pub = work / "ok.pub"
    assert run_cli(["checkpoint", "pubkey", sk, pub]).stdout == b"ok\n"
    assert pub.exists()
    cp = work / "ok.cp"
    assert run_cli(["checkpoint", "issue", state, key, sk, "approval", cp, reg, app]).returncode == 0
    assert cp.exists() and stat.S_IMODE(cp.stat().st_mode) == 0o600
    out_pub = work / "ok2.pub"
    assert run_cli(["rotate-signing-key", state, key, sk, newsk, out_pub, reg, app]).stdout == b"ok\n"
    assert out_pub.exists()
    assert run_cli(["rotate-kek", state, key, newkey, reg, app]).stdout == b"ok\n"
    assert run_cli(["inventory", state, newkey]).returncode == 0

    # 14. 単一の鍵（<鍵>）の語・エージェント向けクライアントの公開コマンドは変わらない
    mode_key = work / "single.kek"
    mode_key.write_bytes(os.urandom(32))
    mode_key.chmod(0o644)
    code, out, err = cli_result(["inventory", state, mode_key])
    assert (code, out, err) == (1, b"rejected\nkey_file_mode\n", b""), (code, out, err)
    for source in ("client.sigil", "client_main.sigil"):
        text = (repo / "kura" / source).read_text(encoding="utf-8")
        assert not re.search(r"key_file_mode|load_secret_32_0600|signing_key", text), source
    client = (repo / "kura" / "client.sigil").read_text(encoding="utf-8") + (repo / "kura" / "client_main.sigil").read_text(encoding="utf-8")
    assert sorted(set(re.findall(r'cmd == "([a-z-]+)"', client))) == ["audit", "call", "requests", "status"], client
print("K23b key input ok")
