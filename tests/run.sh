#!/usr/bin/env bash
# Kura K1・K2・K3a・K3b-1・K3b-2・K4a・K4b・K4c・K5a・K5b・K6a・K6b・K7a・K7b・K7c・K8a・K9a・K9b・K10a・K10b・K11a・K11b・K12a・K13a・K14a・K16a・K16b・K17a・K18a・K19a・K20a・K21a・K22b・K23b・K24b・K25a（欄参照の見張り）・K25c（書き出し読み取りの記述子側の種類確認）の試験と、デモ docs/demo/kura_demo.sigil の検査・実行（K8b）。使い方: SIGIL=/path/to/sigil tests/run.sh（リポジトリの根で実行）
set -euo pipefail
SIGIL="${SIGIL:-sigil}"
cd "$(dirname "$0")/.."

# 状態像（KENT1）の部品を分けて比べる補助（K9a）。引数: 前の状態 後の状態 audit_changed|audit_same
# 部品 0〜4（ttl・保管庫・ゲート・承認簿・要求簿）は常に同じで、5（承認の監査ログ）が変わる／変わらないことを確かめる。
kura_state_parts() {
  python3 - "$1" "$2" "$3" <<'PYEOF2'
import sys
def parts(path):
    data = open(path, "rb").read()
    assert data[:5] == b"KENT1", "bad magic"
    off, out = 5, []
    for _ in range(6):
        n = int.from_bytes(data[off:off + 4], "big")
        out.append(data[off + 4:off + 4 + n])
        off += 4 + n
    assert off == len(data), "trailing data"
    return out
a, b = parts(sys.argv[1]), parts(sys.argv[2])
for i in range(5):
    if a[i] != b[i]:
        sys.exit("部品 %d が変わった" % i)
changed = a[5] != b[5]
if (sys.argv[3] == "audit_changed") != changed:
    sys.exit("承認の監査ログの変化が想定と違う: changed=%s" % changed)
PYEOF2
}

echo "== 1. 検査（型・意図・効果）"
"$SIGIL" check --root . kura/storage.sigil
"$SIGIL" check --root . kura/http.sigil
"$SIGIL" check --root . kura/vault.sigil
"$SIGIL" check --root . tests/vault_k1.sigil
"$SIGIL" check --root . kura/audit.sigil
"$SIGIL" check --root . tests/audit_k2.sigil
"$SIGIL" check --root . tests/checkpoint_k10a.sigil
"$SIGIL" check --root . tests/checkpoint_k10b.sigil
"$SIGIL" check --root . tests/kek_rotation_k11a.sigil
"$SIGIL" check --root . kura/gate.sigil
"$SIGIL" check --root . tests/gate_k3a.sigil
"$SIGIL" check --root . tests/censor_k3b.sigil
"$SIGIL" check --root . kura/approval.sigil
"$SIGIL" check --root . tests/approval_k4a.sigil
"$SIGIL" check --root . kura/approval_request.sigil
"$SIGIL" check --root . tests/approval_request_k4b.sigil
"$SIGIL" check --root . tests/approval_audit_k4c.sigil
"$SIGIL" check --root . tests/exec_k3b2.sigil
"$SIGIL" check --root . tests/demo_k3b2.sigil
"$SIGIL" check --root . tests/persistence_k5a.sigil
"$SIGIL" check --root . tests/persistence_k5b.sigil
"$SIGIL" check --root . kura/entry.sigil
"$SIGIL" check --root . tests/entry_k6a.sigil
"$SIGIL" check --root . kura/cli.sigil
"$SIGIL" check --root . kura/main.sigil
"$SIGIL" check --root . tests/cli_k6b.sigil
"$SIGIL" check --root . kura/server.sigil
"$SIGIL" check --root . kura/server_main.sigil
"$SIGIL" check --root . tests/server_k7a.sigil
"$SIGIL" check --root . kura/client.sigil
"$SIGIL" check --root . kura/client_main.sigil
"$SIGIL" check --root . tests/client_k8a.sigil
"$SIGIL" check --root . tests/denied_k9a.sigil
"$SIGIL" check --root . docs/demo/kura_demo.sigil

echo "== 2. 公開 API に「値を読み出す入口」が無い（ADR 0001 決定 2）"
spec="$("$SIGIL" spec --root . kura/vault.sigil)"
methods="$(printf '%s\n' "$spec" | sed -n 's/^メソッド \(Vault\.[a-z_]*\)（公開）.*/\1/p' | sort | tr '\n' ' ')"
want="Vault.censor Vault.contains Vault.count Vault.from_bytes Vault.hmac Vault.http_call Vault.load_file Vault.names Vault.new Vault.put Vault.rotate_kek Vault.save_file Vault.to_bytes "
if [ "$methods" != "$want" ]; then
  echo "公開メソッドの集合が想定と違う: [$methods] (想定 [$want])" >&2
  echo "新しい公開メソッドを足すときは、秘密の値を返さないことを確認して想定を更新すること" >&2
  exit 1
fi
# 公開の関数・メソッドの戻り値に Secret を含むものが無い
if printf '%s\n' "$spec" | awk '/^(メソッド|関数) .*（公開）/{p=1;next} /^(メソッド|関数|構造体|列挙型) /{p=0} p&&/戻り値:.*Secret/{bad=1} END{exit bad?0:1}'; then
  echo "公開の戻り値に Secret がある" >&2; exit 1
fi
echo "ok: 公開メソッド = $methods"

echo "== 3. 実行試験（0 = 全部通る。0 以外は失敗した検査の番号）"
"$SIGIL" --root . --allow random tests/vault_k1.sigil
echo "全て通った"

echo "== 4. K2 監査ログ: 公開 API の面（ADR 0001 決定 5）"
aspec="$("$SIGIL" spec --root . kura/audit.sigil)"
amethods="$(printf '%s\n' "$aspec" | sed -n 's/^メソッド \(AuditLog\.[a-z_]*\)（公開）.*/\1/p' | sort | tr '\n' ' ')"
awant="AuditLog.append AuditLog.append_digest AuditLog.approval_at AuditLog.can_append AuditLog.first_broken AuditLog.from_bytes AuditLog.head AuditLog.is_intact AuditLog.len AuditLog.load_file AuditLog.matches_head AuditLog.new AuditLog.new_bounded AuditLog.op_at AuditLog.save_file AuditLog.to_bytes "
if [ "$amethods" != "$awant" ]; then
  echo "監査ログの公開メソッドの集合が想定と違う: [$amethods] (想定 [$awant])" >&2
  echo "追記・削除・書き換えの入口を足すときは、追記のみ・連鎖の規則を壊さないことを確認して想定を更新すること" >&2
  exit 1
fi
echo "ok: 監査ログの公開メソッド = $amethods"

echo "== 5. K2 実行試験（0 = 全部通る。0 以外は失敗した検査の番号）"
"$SIGIL" --root . tests/audit_k2.sigil
"$SIGIL" --allow random --root . tests/checkpoint_k10a.sigil
echo "K2 も全て通った"

echo "== 6. K3a・K3b-2 操作ゲート: 公開 API の面（ADR 0001 決定 2・決定 3）"
gspec="$("$SIGIL" spec --root . kura/gate.sigil)"
gmethods="$(printf '%s\n' "$gspec" | sed -n 's/^メソッド \(Gate\.[a-z_]*\)（公開）.*/\1/p' | sort | tr '\n' ' ')"
gwant="Gate.add_op Gate.audit_bytes Gate.audit_len Gate.audit_op_at Gate.call_http Gate.call_http_approved Gate.calls Gate.from_bytes Gate.new Gate.op_specs Gate.run Gate.run_approved Gate.spec_of Gate.to_bytes "
if [ "$gmethods" != "$gwant" ]; then
  echo "操作ゲートの公開メソッドの集合が想定と違う: [$gmethods] (想定 [$gwant])" >&2
  echo "新しい公開メソッドを足すときは、秘密の値を返さず、監査に記録できない場合に実行しないことを確認して想定を更新すること" >&2
  exit 1
fi
# 公開の関数・メソッドの戻り値に Secret を含むものが無い
if printf '%s\n' "$gspec" | awk '/^(メソッド|関数) .*（公開）/{p=1;next} /^(メソッド|関数|構造体|列挙型) /{p=0} p&&/戻り値:.*Secret/{bad=1} END{exit bad?0:1}'; then
  echo "操作ゲートの公開の戻り値に Secret がある" >&2; exit 1
fi
echo "ok: 操作ゲートの公開メソッド = $gmethods"

echo "== 7. K3a 実行試験（0 = 全部通る。0 以外は失敗した検査の番号）"
"$SIGIL" --root . --allow random tests/gate_k3a.sigil
echo "K3a も全て通った"

echo "== 8. K3b-1 検閲の実行試験（0 = 全部通る。0 以外は失敗した検査の番号）"
"$SIGIL" --root . --allow random tests/censor_k3b.sigil
echo "K3b-1 も全て通った"

echo "== 9. K4a 承認: 公開 API の面（ADR 0001 決定 2）"
pspec="$("$SIGIL" spec --root . kura/approval.sigil)"
pmethods="$(printf '%s\n' "$pspec" | sed -n 's/^メソッド \(ApprovalBook\.[a-z_]*\)（公開）.*/\1/p' | sort | tr '\n' ' ')"
pwant="ApprovalBook.from_bytes ApprovalBook.image ApprovalBook.issue ApprovalBook.issue_digest ApprovalBook.len ApprovalBook.load_file ApprovalBook.new ApprovalBook.redeem ApprovalBook.save_file ApprovalBook.to_bytes "
if [ "$pmethods" != "$pwant" ]; then
  echo "承認簿の公開メソッドの集合が想定と違う: [$pmethods] (想定 [$pwant])" >&2
  echo "新しい公開メソッドを足すときは、トークンを返さず、単回使用・内容への結び付けを壊さないことを確認して想定を更新すること" >&2
  exit 1
fi
# 公開の関数・メソッドの戻り値に Secret を含むものが無い（K5b: 像の保存・復元の入口を足したため）
if printf '%s\n' "$pspec" | awk '/^(メソッド|関数) .*（公開）/{p=1;next} /^(メソッド|関数|構造体|列挙型) /{p=0} p&&/戻り値:.*Secret/{bad=1} END{exit bad?0:1}'; then
  echo "kura/approval.sigil の公開の戻り値に Secret がある" >&2; exit 1
fi
echo "ok: 承認簿の公開メソッド = $pmethods"

echo "== 10. K4a 実行試験（0 = 全部通る。0 以外は失敗した検査の番号）"
"$SIGIL" --root . --allow random tests/approval_k4a.sigil
echo "K4a も全て通った"

echo "== 11. K3b-2 実 API 呼び出し: 公開 API の面と実行試験・最小デモ"
hspec="$("$SIGIL" spec --root . kura/http.sigil)"
hmethods="$(printf '%s\n' "$hspec" | sed -n 's/^メソッド \(ApiReply\.[a-z_]*\)（公開）.*/\1/p' | sort | tr '\n' ' ')"
hwant="ApiReply.body ApiReply.status "
if [ "$hmethods" != "$hwant" ]; then
  echo "ApiReply の公開メソッドの集合が想定と違う: [$hmethods] (想定 [$hwant])" >&2
  exit 1
fi
if printf '%s\n' "$hspec" | awk '/^(メソッド|関数) .*（公開）/{p=1;next} /^(メソッド|関数|構造体|列挙型) /{p=0} p&&/戻り値:.*Secret/{bad=1} END{exit bad?0:1}'; then
  echo "kura/http.sigil の公開の戻り値に Secret がある" >&2; exit 1
fi
echo "ok: ApiReply の公開メソッド = $hmethods"
"$SIGIL" --root . --allow random --allow clock --allow net.server=127.0.0.1:* --allow net.client=127.0.0.1:* tests/exec_k3b2.sigil
echo "K3b-2 実行試験も全て通った"
"$SIGIL" --root . --allow console --allow random --allow clock --allow net.server=127.0.0.1:* --allow net.client=127.0.0.1:* tests/demo_k3b2.sigil
echo "K3b-2 最小デモも通った"

echo "== 12. K4b 承認要求の経路の核: 公開 API の面と実行試験（ADR 0001 決定 2・決定 3）"
qspec="$("$SIGIL" spec --root . kura/approval_request.sigil)"
qmethods="$(printf '%s\n' "$qspec" | sed -n 's/^メソッド \(RequestQueue\.[a-z_]*\)（公開）.*/\1/p' | sort | tr '\n' ' ')"
qwant="RequestQueue.all RequestQueue.approve RequestQueue.approve_audited RequestQueue.from_bytes RequestQueue.get RequestQueue.image RequestQueue.len RequestQueue.load_file RequestQueue.new RequestQueue.pending RequestQueue.reject RequestQueue.reject_audited RequestQueue.save_file RequestQueue.submit RequestQueue.submit_audited RequestQueue.to_bytes "
if [ "$qmethods" != "$qwant" ]; then
  echo "承認要求待ち行列の公開メソッドの集合が想定と違う: [$qmethods] (想定 [$qwant])" >&2
  exit 1
fi
if printf '%s\n' "$qspec" | awk '/^(メソッド|関数) .*（公開）/{p=1;next} /^(メソッド|関数|構造体|列挙型) /{p=0} p&&/戻り値:.*Secret/{bad=1} END{exit bad?0:1}'; then
  echo "kura/approval_request.sigil の公開の戻り値に Secret がある" >&2; exit 1
fi
echo "ok: RequestQueue の公開メソッド = $qmethods"
"$SIGIL" --root . --allow random tests/approval_request_k4b.sigil
echo "K4b も全て通った"

echo "== 13. K4c 承認イベントの監査ログ直接追記: 実行試験（0 = 全部通る。0 以外は失敗した検査の番号）"
"$SIGIL" --root . --allow random tests/approval_audit_k4c.sigil
echo "K4c も全て通った"

echo "== 14. K5a ファイル保存と max_entries 保持: 実行試験（0 = 全部通る。0 以外は失敗した検査の番号）"
KURA_TMP="$(mktemp -d)"
trap 'rm -rf "$KURA_TMP"' EXIT
KURA_TEST_DIR="$KURA_TMP" "$SIGIL" --root . --allow random --allow env.get=KURA_TEST_DIR --allow fs.read="$KURA_TMP" --allow fs.write="$KURA_TMP" tests/persistence_k5a.sigil
echo "K5a も全て通った"

echo "== 15. K5b 承認簿・要求簿の像の保存・復元と監査タグの承認者名上限: 実行試験（0 = 全部通る。0 以外は失敗した検査の番号）"
KURA_TMP_B="$(mktemp -d)"
trap 'rm -rf "$KURA_TMP" "$KURA_TMP_B"' EXIT
KURA_TEST_DIR="$KURA_TMP_B" "$SIGIL" --root . --allow random --allow env.get=KURA_TEST_DIR --allow fs.read="$KURA_TMP_B" --allow fs.write="$KURA_TMP_B" tests/persistence_k5b.sigil
echo "K5b も全て通った"

echo "== 16. K6a 入口の核: 公開 API の面（秘密を読み出す入口が無い。ADR 0001 決定 2）"
espec="$("$SIGIL" spec --root . kura/entry.sigil)"
emethods="$(printf '%s\n' "$espec" | sed -n 's/^メソッド \(KuraEntry\.[a-z_]*\)（公開）.*/\1/p' | sort | tr '\n' ' ')"
ewant="KuraEntry.audit_export KuraEntry.audit_summary KuraEntry.call KuraEntry.create KuraEntry.decide KuraEntry.denied_attempts KuraEntry.from_bytes KuraEntry.load_file KuraEntry.matches_credentials KuraEntry.matches_signing_pubkey KuraEntry.op_specs KuraEntry.put_secret KuraEntry.record_denied_attempt KuraEntry.record_restore KuraEntry.register_op KuraEntry.request_status KuraEntry.requests KuraEntry.resign_audit_checkpoint KuraEntry.rotate_credentials KuraEntry.rotate_kek KuraEntry.rotate_signing_key KuraEntry.save_file KuraEntry.secret_names KuraEntry.sign_audit_checkpoint KuraEntry.to_bytes KuraEntry.verify_audit_checkpoint KuraEntry.verify_audit_checkpoint_exact "
if [ "$emethods" != "$ewant" ]; then
  echo "入口の公開メソッドの集合が想定と違う: [$emethods] (想定 [$ewant])" >&2
  echo "新しい公開メソッドを足すときは、秘密・承認トークン・生の引数を返さないことを確認して想定を更新すること" >&2
  exit 1
fi
if printf '%s\n' "$espec" | awk '/^(メソッド|関数) .*（公開）/{p=1;next} /^(メソッド|関数|構造体|列挙型) /{p=0} p&&/戻り値:.*(Secret|Held)/{bad=1} END{exit bad?0:1}'; then
  echo "kura/entry.sigil の公開の戻り値に Secret・承認トークンがある" >&2; exit 1
fi
echo "ok: 入口の公開メソッド = $emethods"

echo "== 17. K6a 入口の核: 実行試験（0 = 全部通る。0 以外は失敗した検査の番号）"
KURA_TMP_C="$(mktemp -d)"
trap 'rm -rf "$KURA_TMP" "$KURA_TMP_B" "$KURA_TMP_C"' EXIT
KURA_TEST_DIR="$KURA_TMP_C" "$SIGIL" --root . --allow random --allow clock --allow env.get=KURA_TEST_DIR --allow net.server=127.0.0.1:* --allow net.client=127.0.0.1:* --allow fs.read="$KURA_TMP_C" --allow fs.write="$KURA_TMP_C" tests/entry_k6a.sigil
echo "K6a も全て通った"

echo "== 18. K6b ローカル CLI: 公開 API の面（秘密を読み出す入口・コマンドが無い。ADR 0001 決定 2）"
cspec="$("$SIGIL" spec --root . kura/cli.sigil)"
cfuncs="$(printf '%s\n' "$cspec" | sed -n 's/^関数 \([a-z_]*\)（公開）.*/\1/p' | sort | tr '\n' ' ')"
cwant="needs_input run_cli "
if [ "$cfuncs" != "$cwant" ]; then
  echo "CLI の公開関数の集合が想定と違う: [$cfuncs] (想定 [$cwant])" >&2
  echo "新しい公開関数を足すときは、秘密・承認トークン・生の引数を返さないことを確認して想定を更新すること" >&2
  exit 1
fi
# コマンド名の分岐は固定の 18 個だけ。値を読み出す名前（get/read/show/export/dump/cat）の分岐が無い
cmds="$(sed -n 's/^  if cmd == "\([a-z-]*\)" {$/\1/p' kura/cli.sigil | sort | tr '\n' ' ')"
ccmds="audit audit-export backup backup-verify call checkpoint decide init inventory pending-export put register requests restore rotate-credentials rotate-kek rotate-signing-key status "
if [ "$cmds" != "$ccmds" ]; then
  echo "CLI のコマンドの集合が想定と違う: [$cmds] (想定 [$ccmds])" >&2
  exit 1
fi
echo "ok: CLI の公開関数 = $cfuncs / コマンド = $cmds"

echo "== 19. K6b ローカル CLI: 実行試験（0 = 全部通る。0 以外は失敗した検査の番号）"
KURA_TMP_D="$(mktemp -d)"
trap 'rm -rf "$KURA_TMP" "$KURA_TMP_B" "$KURA_TMP_C" "$KURA_TMP_D"' EXIT
KURA_TEST_DIR="$KURA_TMP_D" "$SIGIL" --root . --allow random --allow clock --allow env.get=KURA_TEST_DIR --allow net.server=127.0.0.1:* --allow net.client=127.0.0.1:* --allow fs.read="$KURA_TMP_D" --allow fs.write="$KURA_TMP_D" tests/cli_k6b.sigil
echo "K6b も全て通った"

echo "== 20. K6b ローカル CLI: 実バイナリでの一周（承認が要る操作は実行されず、秘密が状態ファイル・出力に出ない）"
KURA_TMP_E="$(mktemp -d)"
trap 'rm -rf "$KURA_TMP" "$KURA_TMP_B" "$KURA_TMP_C" "$KURA_TMP_D" "$KURA_TMP_E"' EXIT
"$SIGIL" build --raw-argv kura/main.sigil main -o "$KURA_TMP_E/kura" >/dev/null
(umask 077; head -c 32 /dev/urandom > "$KURA_TMP_E/kek")
K="$KURA_TMP_E/kura"; ST="$KURA_TMP_E/state"; KEK="$KURA_TMP_E/kek"
"$K" init "$ST" "$KEK" 3600 >/dev/null
if "$K" init "$ST" "$KEK" 3600 >"$KURA_TMP_E/out2" 2>&1; then echo "既存の状態ファイルへの init が成功した" >&2; exit 1; fi
printf 'dummy-cli-secret-K6B-SMOKE\n' | "$K" put "$ST" "$KEK" api/demo >"$KURA_TMP_E/out3"
printf 'deploy\n1\n127.0.0.1:9\nPOST\n/v1/pay\napi/demo\n3\nyes\n' | "$K" register "$ST" "$KEK" >/dev/null
printf 'dummy-cli-arg-K6B-SMOKE\n' | "$K" call "$ST" "$KEK" agent-1 deploy 127.0.0.1:9 POST /v1/pay >"$KURA_TMP_E/out4"
grep -qx pending "$KURA_TMP_E/out4"
if "$K" decide "$ST" "$KEK" 1 allow agent-1 >"$KURA_TMP_E/out5" 2>&1; then echo "行為者本人の決定が成功した" >&2; exit 1; fi
grep -qx self_approval "$KURA_TMP_E/out5"
"$K" decide "$ST" "$KEK" 1 allow alice >"$KURA_TMP_E/out6"
"$K" requests "$ST" "$KEK" >"$KURA_TMP_E/out7"
"$K" audit "$ST" "$KEK" >"$KURA_TMP_E/out8"
if "$K" bogus >"$KURA_TMP_E/out9" 2>&1; then echo "未知のコマンドが成功した" >&2; exit 1; fi
if flock -x "$KURA_TMP_E/.state.lock" "$K" call "$ST" "$KEK" agent-1 deploy 127.0.0.1:9 POST /v1/pay </dev/null >"$KURA_TMP_E/out10" 2>&1; then echo "排他ロック保持中の call が成功した" >&2; exit 1; fi
grep -qx busy "$KURA_TMP_E/out10"
if grep -q 'dummy-cli-' "$ST" "$KURA_TMP_E"/out*; then echo "秘密・依頼の引数が状態ファイルまたは出力に現れた" >&2; exit 1; fi
[ "$(stat -c %a "$ST")" = "600" ] || { echo "状態ファイルの権限が 0600 でない" >&2; exit 1; }
[ "$(stat -c %a "$KURA_TMP_E/.state.lock")" = "600" ] || { echo "ロックファイルの権限が 0600 でない" >&2; exit 1; }
echo "K6b 実バイナリの一周も通った"

echo "== 21. K7a ローカル常駐サーバー最小版: 公開 API の面（秘密・承認トークンを返す入口が無い。ADR 0001 決定 2）"
sspec="$("$SIGIL" spec --root . kura/server.sigil)"
sfuncs="$(printf '%s\n' "$sspec" | sed -n 's/^関数 \([a-z_]*\)（公開）.*/\1/p' | sort | tr '\n' ' ')"
swant_f="parse_server_args server_config "
if [ "$sfuncs" != "$swant_f" ]; then
  echo "サーバーの公開関数の集合が想定と違う: [$sfuncs] (想定 [$swant_f])" >&2
  exit 1
fi
smethods="$(printf '%s\n' "$sspec" | sed -n 's/^メソッド \(LocalServer\.[a-z_]*\)（公開）.*/\1/p' | sort | tr '\n' ' ')"
swant_m="LocalServer.local_port LocalServer.open LocalServer.serve "
if [ "$smethods" != "$swant_m" ]; then
  echo "LocalServer の公開メソッドの集合が想定と違う: [$smethods] (想定 [$swant_m])" >&2
  exit 1
fi
if printf '%s\n' "$sspec" | awk '/^(メソッド|関数) .*（公開）/{p=1;next} /^(メソッド|関数|構造体|列挙型) /{p=0} p&&/戻り値:.*(Secret|Held)/{bad=1} END{exit bad?0:1}'; then
  echo "kura/server.sigil の公開の戻り値に Secret・承認トークンがある" >&2; exit 1
fi
echo "ok: サーバーの公開関数 = $sfuncs / メソッド = $smethods"

echo "== 22. K7a ローカル常駐サーバー最小版: 境界検証の実行試験（0 = 全部通る。0 以外は失敗した検査の番号）"
KURA_TMP_F="$(mktemp -d)"
trap 'rm -rf "$KURA_TMP" "$KURA_TMP_B" "$KURA_TMP_C" "$KURA_TMP_D" "$KURA_TMP_E" "$KURA_TMP_F"' EXIT
KURA_TEST_DIR="$KURA_TMP_F" "$SIGIL" --root . --allow random --allow clock --allow env.get=KURA_TEST_DIR --allow net.server=127.0.0.1:* --allow net.client=127.0.0.1:* --allow fs.read="$KURA_TMP_F" --allow fs.write="$KURA_TMP_F" tests/server_k7a.sigil
echo "K7a 境界検証も全て通った"

echo "== 23. K7a ローカル常駐サーバー最小版: 実バイナリでの一周（127.0.0.1 限定・ロック競合拒否・秘密非漏えい）"
"$SIGIL" build --raw-argv kura/server_main.sigil main -o "$KURA_TMP_F/kura-server" >/dev/null
SRV="$KURA_TMP_F/kura-server"; SST="$KURA_TMP_F/srv.state"; SKEK="$KURA_TMP_F/srv.kek"
(umask 077; head -c 32 /dev/urandom > "$SKEK")
"$K" init "$SST" "$SKEK" 600 >/dev/null
echo "== K7b 承認資格の起動検査と決定経路の分離"
REGISTRATION="$KURA_TMP_F/registration"
(umask 077; printf 'dummy-registration-%013d' 1 > "$REGISTRATION")
APPROVAL="$KURA_TMP_F/approval"
(umask 077; printf 'dummy-srv-approval-%013d' 1 > "$APPROVAL")
(umask 077; printf short > "$KURA_TMP_F/short")
install -m 0644 "$APPROVAL" "$KURA_TMP_F/public"
install -m 0600 "$SKEK" "$KURA_TMP_F/key_copy"
echo "== K9b 両資格の検査と同一値の拒否"
reject_start() {
  local reason=$1
  shift
  local rc=0
  timeout 5 "$SRV" "$SST" "$SKEK" "$@" 0 >"$KURA_TMP_F/err_auth" 2>&1 || rc=$?
  [ "$rc" -ne 0 ] && [ "$rc" -ne 124 ] || exit 1
  grep -qx "$reason" "$KURA_TMP_F/err_auth"
  if grep -qx listening "$KURA_TMP_F/err_auth"; then exit 1; fi
}
reject_start usage "$APPROVAL"
for invalid in "$KURA_TMP_F/missing" "$KURA_TMP_F/short" "$SKEK"; do
  reject_start bad_approval_file "$REGISTRATION" "$invalid"
  reject_start bad_registration_file "$invalid" "$APPROVAL"
done
# 権限が 0600 でない資格は credential_file_mode、鍵と同値の資格は same_key（K22b・ADR 0017）
reject_start credential_file_mode "$REGISTRATION" "$KURA_TMP_F/public"
reject_start credential_file_mode "$KURA_TMP_F/public" "$APPROVAL"
reject_start same_key "$REGISTRATION" "$KURA_TMP_F/key_copy"
reject_start same_key "$KURA_TMP_F/key_copy" "$APPROVAL"
install -m 0600 "$REGISTRATION" "$KURA_TMP_F/registration_copy"
reject_start same_credentials "$REGISTRATION" "$REGISTRATION"
reject_start same_credentials "$REGISTRATION" "$KURA_TMP_F/registration_copy"
if "$SRV" "$SST" "$SKEK" "$REGISTRATION" "$APPROVAL" 0.0.0.0 0 >"$KURA_TMP_F/err_host" 2>&1; then echo "0.0.0.0 待ち受けが成功した" >&2; exit 1; fi
grep -qx host_not_loopback "$KURA_TMP_F/err_host"
if "$SRV" "$KURA_TMP_F/missing.state" "$SKEK" "$REGISTRATION" "$APPROVAL" 127.0.0.1 0 >"$KURA_TMP_F/err_miss" 2>&1; then echo "不存在状態ファイルで起動が成功した" >&2; exit 1; fi
"$SRV" "$SST" "$SKEK" "$REGISTRATION" "$APPROVAL" 127.0.0.1 0 >"$KURA_TMP_F/srv.out" 2>"$KURA_TMP_F/srv.err" &
SRV_PID=$!
trap 'kill "$SRV_PID" 2>/dev/null || true; rm -rf "$KURA_TMP" "$KURA_TMP_B" "$KURA_TMP_C" "$KURA_TMP_D" "$KURA_TMP_E" "$KURA_TMP_F"' EXIT
SRV_PORT=""
for _ in $(seq 1 50); do
  if [ "$(wc -l < "$KURA_TMP_F/srv.out")" -ge 2 ]; then
    SRV_PORT="$(sed -n '2p' "$KURA_TMP_F/srv.out")"
    break
  fi
  sleep 0.1
done
[ -n "$SRV_PORT" ] || { echo "サーバーの待ち受けポートが取得できない" >&2; exit 1; }
grep -qx listening "$KURA_TMP_F/srv.out"
# 常駐中は同じ状態ファイルへの CLI 書き込みが排他ロックで busy 拒否される
if "$K" put "$SST" "$SKEK" api/conflict <<< "dummy-conflict" >"$KURA_TMP_F/err_busy" 2>&1; then echo "サーバー常駐中の CLI put が成功した" >&2; exit 1; fi
grep -qx busy "$KURA_TMP_F/err_busy"
# HTTP で秘密登録・読み出し拒否・仕様登録・依頼(pending)・自己承認拒否・許可・監査確認を一周
secrets_body=$'api/demo\ndummy-srv-secret-K7A-SMOKE\n'
{ cat "$REGISTRATION"; printf '\n%s' "$secrets_body"; } | curl -sS -f --data-binary @- "http://127.0.0.1:${SRV_PORT}/v1/secrets" >"$KURA_TMP_F/r1"
grep -qx ok "$KURA_TMP_F/r1"
CODE_GET="$(curl -sS -o "$KURA_TMP_F/r_get" -w '%{http_code}' "http://127.0.0.1:${SRV_PORT}/v1/secrets")"
[ "$CODE_GET" = "405" ] || { echo "GET /v1/secrets が 405 でない: $CODE_GET" >&2; exit 1; }
ops_body=$'pay\n1\n127.0.0.1:9\nPOST\n/v1/pay\napi/demo\n3\nyes\n'
# K7c: 既存秘密の上書きと新規仕様の登録を拒否し、監査以外の状態を保つ。
cp "$SST" "$KURA_TMP_F/before_registration"
for route in secrets ops; do
  payload="$ops_body"
  if [ "$route" = secrets ]; then payload=$'api/demo\ndummy-srv-replacement\n'; fi
  for kind in missing wrong; do
    response="$KURA_TMP_F/r_${kind}_${route}"
    {
      if [ "$kind" = wrong ]; then printf 'dummy-srv-approval-%013d\n' 2; fi
      printf '%s' "$payload"
    } | curl -sS -o "$response" -w '%{http_code}\n' --data-binary @- "http://127.0.0.1:${SRV_PORT}/v1/$route" | grep -qx 403
    grep -qx approval_required "$response"
    # K9a: 試みは承認の監査ログへ 1 件記録される。保管庫・仕様・要求・承認簿は変わらない
    kura_state_parts "$KURA_TMP_F/before_registration" "$SST" audit_changed
    cp "$SST" "$KURA_TMP_F/before_registration"
  done
done
{ cat "$REGISTRATION"; printf '\n%s' "$ops_body"; } | curl -sS -f --data-binary @- "http://127.0.0.1:${SRV_PORT}/v1/ops" >"$KURA_TMP_F/r2"
grep -qx ok "$KURA_TMP_F/r2"
curl -sS -f --data-binary $'agent-1\npay\n127.0.0.1:9\nPOST\n/v1/pay\ndummy-srv-arg-K7A-SMOKE' "http://127.0.0.1:${SRV_PORT}/v1/call" >"$KURA_TMP_F/r3"
grep -qx pending "$KURA_TMP_F/r3"
cp "$SST" "$KURA_TMP_F/before"
for verdict in allow reject; do
  for kind in missing wrong; do
    {
      if [ "$kind" = wrong ]; then printf 'dummy-srv-approval-%013d\n' 2; fi
      printf '%s\nalice\n' "$verdict"
    } | curl -sS -o "$KURA_TMP_F/r_${kind}_${verdict}" -w '%{http_code}\n' --data-binary @- "http://127.0.0.1:${SRV_PORT}/v1/requests/1/decide" | grep -qx 403
    grep -qx approval_required "$KURA_TMP_F/r_${kind}_${verdict}"
    kura_state_parts "$KURA_TMP_F/before" "$SST" audit_changed
    cp "$SST" "$KURA_TMP_F/before"
  done
done
curl -fsS "http://127.0.0.1:${SRV_PORT}/v1/requests/1" >"$KURA_TMP_F/r_pending"
grep -qx pending "$KURA_TMP_F/r_pending"
CODE_SELF="$({ cat "$APPROVAL"; printf '\nallow\nagent-1\n'; } | curl -sS -o "$KURA_TMP_F/r_self" -w '%{http_code}' --data-binary @- "http://127.0.0.1:${SRV_PORT}/v1/requests/1/decide")"
[ "$CODE_SELF" = "403" ] || { echo "自己承認が 403 でない: $CODE_SELF" >&2; exit 1; }
grep -qx self_approval "$KURA_TMP_F/r_self"
{ cat "$APPROVAL"; printf '\nallow\nalice\n'; } | curl -sS -f --data-binary @- "http://127.0.0.1:${SRV_PORT}/v1/requests/1/decide" >"$KURA_TMP_F/r4"
grep -qx approved "$KURA_TMP_F/r4"
curl -sS -f "http://127.0.0.1:${SRV_PORT}/v1/audit" >"$KURA_TMP_F/r5"
grep -qx intact "$KURA_TMP_F/r5"
kill "$SRV_PID" 2>/dev/null || true
wait "$SRV_PID" 2>/dev/null || true
if grep -q 'dummy-srv-' "$SST" "$KURA_TMP_F"/r* "$KURA_TMP_F/srv.out" "$KURA_TMP_F/srv.err"; then echo "秘密・依頼の引数が状態ファイルまたは出力に現れた" >&2; exit 1; fi
[ "$(stat -c %a "$SST")" = "600" ] || { echo "状態ファイルの権限が 0600 でない" >&2; exit 1; }
[ "$(stat -c %a "$KURA_TMP_F/.srv.state.lock")" = "600" ] || { echo "ロックファイルの権限が 0600 でない" >&2; exit 1; }
echo "K7a 実バイナリの一周も通った"

echo "== 24. K8a エージェント向けクライアント: 公開 API・コマンド・ファイル非接触の面（登録・決定・秘密読み出し・人間用資格の経路が無い。ADR 0001 決定 2）"
clspec="$("$SIGIL" spec --root . kura/client.sigil)"
clfuncs="$(printf '%s\n' "$clspec" | sed -n 's/^関数 \([a-z_]*\)（公開）.*/\1/p' | sort | tr '\n' ' ')"
clwant="needs_input run_client "
if [ "$clfuncs" != "$clwant" ]; then
  echo "クライアントの公開関数の集合が想定と違う: [$clfuncs] (想定 [$clwant])" >&2
  exit 1
fi
clcmds="$(sed -n 's/^  if cmd == "\([a-z]*\)" {$/\1/p' kura/client.sigil | sort | tr '\n' ' ')"
clwant_cmds="audit call requests status "
if [ "$clcmds" != "$clwant_cmds" ]; then
  echo "クライアントのコマンドの集合が想定と違う: [$clcmds] (想定 [$clwant_cmds])" >&2
  exit 1
fi
# コメントを除いた本文に、登録・決定の経路、資格、ファイル・鍵・秘密の型が現れない
code_only="$(cat kura/client.sigil kura/client_main.sigil | grep -v '^ *//')"
for forbidden in '/v1/secrets' '/v1/ops' '/decide' 'approval' 'File' 'Path' 'read_bounded' 'Secret' 'Vault' 'KuraEntry' 'use kura\.server\.' 'use kura\.cli\.'; do
  if printf '%s\n' "$code_only" | grep -q -- "$forbidden"; then
    echo "クライアントに禁止された経路・型が現れた: $forbidden" >&2; exit 1
  fi
done
# 効果は net.client・task.suspend（と入口の console・env・process）だけで、fs を持たない
if printf '%s\n' "$code_only" | grep '^ *effects' | grep -q 'fs'; then
  echo "クライアントが fs 効果を持つ" >&2; exit 1
fi
echo "ok: クライアントの公開関数 = $clfuncs / コマンド = $clcmds"

echo "== 25. K8a エージェント向けクライアント: 境界検証の実行試験（0 = 全部通る。0 以外は失敗した検査の番号）"
KURA_TMP_G="$(mktemp -d)"
trap 'kill "$SRV_PID" 2>/dev/null || true; rm -rf "$KURA_TMP" "$KURA_TMP_B" "$KURA_TMP_C" "$KURA_TMP_D" "$KURA_TMP_E" "$KURA_TMP_F" "$KURA_TMP_G"' EXIT
KURA_TEST_DIR="$KURA_TMP_G" "$SIGIL" --root . --allow random --allow clock --allow env.get=KURA_TEST_DIR --allow net.server=127.0.0.1:* --allow net.client=127.0.0.1:* --allow fs.read="$KURA_TMP_G" --allow fs.write="$KURA_TMP_G" tests/client_k8a.sigil
echo "K8a 境界検証も全て通った"

echo "== 26. K8a エージェント向けクライアント: 実バイナリでの一周（サーバー実バイナリ + クライアント実バイナリ。登録・決定は人間用資格つき HTTP）"
"$SIGIL" build --raw-argv kura/client_main.sigil main -o "$KURA_TMP_G/kura-client" >/dev/null
CL="$KURA_TMP_G/kura-client"; GST="$KURA_TMP_G/g.state"; GKEK="$KURA_TMP_G/g.kek"; GAPP="$KURA_TMP_G/g.approval"
(umask 077; head -c 32 /dev/urandom > "$GKEK")
(umask 077; printf 'dummy-cl-approval-%014d' 1 > "$GAPP")
"$K" init "$GST" "$GKEK" 600 >/dev/null
"$SRV" "$GST" "$GKEK" "$REGISTRATION" "$GAPP" 127.0.0.1 0 >"$KURA_TMP_G/srv.out" 2>"$KURA_TMP_G/srv.err" &
SRV_PID=$!
GPORT=""
for _ in $(seq 1 50); do
  if [ "$(wc -l < "$KURA_TMP_G/srv.out")" -ge 2 ]; then GPORT="$(sed -n '2p' "$KURA_TMP_G/srv.out")"; break; fi
  sleep 0.1
done
[ -n "$GPORT" ] || { echo "サーバーの待ち受けポートが取得できない" >&2; exit 1; }
{ cat "$REGISTRATION"; printf '\napi/demo\ndummy-cl-secret-K8A-SMOKE\n'; } | curl -sS -f --data-binary @- "http://127.0.0.1:${GPORT}/v1/secrets" >/dev/null
{ cat "$REGISTRATION"; printf '\npay\n1\n127.0.0.1:9\nPOST\n/v1/pay\napi/demo\n3\nyes\n'; } | curl -sS -f --data-binary @- "http://127.0.0.1:${GPORT}/v1/ops" >/dev/null
# 操作依頼（承認が要るので pending）。依頼の引数は標準入力で、コマンド引数に残さない
printf 'dummy-cl-arg-K8A-SMOKE\n' | "$CL" "$GPORT" call agent-1 pay 127.0.0.1:9 POST /v1/pay >"$KURA_TMP_G/c1"
[ "$(cat "$KURA_TMP_G/c1")" = "$(printf 'ok\npending\n1')" ]
"$CL" "$GPORT" requests >"$KURA_TMP_G/c2"
"$CL" 127.0.0.1 "$GPORT" status 1 >"$KURA_TMP_G/c3"
grep -qx pending "$KURA_TMP_G/c3"
"$CL" "$GPORT" audit >"$KURA_TMP_G/c4"
grep -qx intact "$KURA_TMP_G/c4"
# 登録・決定・秘密読み出しのコマンドは存在しない（使い方の誤り 2）。127.0.0.1 以外は接続前に拒否（1）
for bad in "put api/demo" "register" "decide 1 allow alice" "secrets" "ops" "get api/demo" "read api/demo"; do
  set +e
  # shellcheck disable=SC2086
  "$CL" "$GPORT" $bad </dev/null >"$KURA_TMP_G/bad.out" 2>&1
  rc=$?
  set -e
  [ "$rc" = 2 ] || { echo "禁止コマンド [$bad] の終了コードが 2 でない: $rc" >&2; exit 1; }
  grep -qx usage "$KURA_TMP_G/bad.out"
done
for host in localhost 0.0.0.0 ::1 127.0.0.2; do
  set +e
  "$CL" "$host" "$GPORT" audit >"$KURA_TMP_G/bad.out" 2>&1
  rc=$?
  set -e
  [ "$rc" = 1 ] || { echo "ホスト [$host] の終了コードが 1 でない: $rc" >&2; exit 1; }
  grep -qx host_not_loopback "$KURA_TMP_G/bad.out"
done
# 拒否の理由がそのまま伝わる（仕様に無い操作）
set +e
"$CL" "$GPORT" call agent-1 nosuch 127.0.0.1:9 POST /v1/pay </dev/null >"$KURA_TMP_G/c5" 2>&1
rc=$?
set -e
[ "$rc" = 1 ] || { echo "仕様に無い操作の終了コードが 1 でない: $rc" >&2; exit 1; }
grep -qx unknown_op "$KURA_TMP_G/c5"
# 人間側の決定（資格つき）の後、クライアントからの再依頼は宛先へ届く（受け口は無いので exec 失敗系の拒否になり、成功を装わない）
{ cat "$GAPP"; printf '\nallow\nalice\n'; } | curl -sS -f --data-binary @- "http://127.0.0.1:${GPORT}/v1/requests/1/decide" >/dev/null
set +e
printf 'dummy-cl-arg-K8A-SMOKE\n' | "$CL" "$GPORT" call agent-1 pay 127.0.0.1:9 POST /v1/pay >"$KURA_TMP_G/c6" 2>&1
rc=$?
set -e
[ "$rc" = 1 ] || { echo "宛先に受け口が無いときの終了コードが 1 でない: $rc" >&2; exit 1; }
grep -qx rejected "$KURA_TMP_G/c6"
kill "$SRV_PID" 2>/dev/null || true
wait "$SRV_PID" 2>/dev/null || true
if grep -q 'dummy-cl-' "$GST" "$KURA_TMP_G"/c* "$KURA_TMP_G/srv.out" "$KURA_TMP_G/srv.err" "$KURA_TMP_G/bad.out"; then echo "秘密・依頼の引数が状態ファイルまたは出力に現れた" >&2; exit 1; fi
# サーバーを止めた後は接続できず、成功を装わない
set +e
"$CL" "$GPORT" audit >"$KURA_TMP_G/c7" 2>&1
rc=$?
set -e
[ "$rc" = 1 ] || { echo "サーバー停止後の終了コードが 1 でない: $rc" >&2; exit 1; }
grep -qx connect_failed "$KURA_TMP_G/c7"
echo "K8a 実バイナリの一周も通った"

echo "== 27. K8b デモ手順書の部品デモ（docs/demo/kura_demo.sigil）が検査と実行を通る（0 = 最後まで期待どおり）"
"$SIGIL" --root . --allow console --allow random docs/demo/kura_demo.sigil >"$KURA_TMP_G/demo.out"
tail -n 1 "$KURA_TMP_G/demo.out" | grep -qx 'デモは最後まで期待どおりに動いた'
echo "K8b デモも通った"

echo "== 28. K9a 資格なし・誤資格の試みの監査記録: 入口の核（経路の種別だけを記録・上限と suppressed・復元・正規の決定は妨げない。0 = 全部通る）"
"$SIGIL" --root . --allow random --allow clock --allow net.client=127.0.0.1:9 tests/denied_k9a.sigil
echo "K9a 入口の核も全て通った"

echo "== 29. K9a 実バイナリでの一周（403 の維持・記録・資格の値を残さない・連続試みの上限・再起動後の復元）"
KD="$KURA_TMP_G/k9a"; mkdir -p "$KD"
KST="$KD/state"; KKEK="$KD/kek"; KAPP="$KD/approval"
(umask 077; head -c 32 /dev/urandom > "$KKEK")
(umask 077; printf 'dummy-k9a-approval-%013d' 1 > "$KAPP")
"$K" init "$KST" "$KKEK" 600 >/dev/null
start_k9a() {
  : > "$KD/srv.out"
  "$SRV" "$KST" "$KKEK" "$REGISTRATION" "$KAPP" 127.0.0.1 0 >"$KD/srv.out" 2>"$KD/srv.err" &
  SRV_PID=$!
  KPORT=""
  for _ in $(seq 1 50); do
    if [ "$(wc -l < "$KD/srv.out")" -ge 2 ]; then KPORT="$(sed -n '2p' "$KD/srv.out")"; break; fi
    sleep 0.1
  done
  [ -n "$KPORT" ] || { echo "サーバーの待ち受けポートが取得できない" >&2; exit 1; }
}
audit_len() { "$CL" "$KPORT" audit | sed -n '4p'; }
start_k9a
{ cat "$REGISTRATION"; printf '\napi/demo\ndummy-k9a-secret-K9A-SMOKE\n'; } | curl -sS -f --data-binary @- "http://127.0.0.1:${KPORT}/v1/secrets" >/dev/null
{ cat "$REGISTRATION"; printf '\npay\n1\n127.0.0.1:9\nPOST\n/v1/pay\napi/demo\n3\nyes\n'; } | curl -sS -f --data-binary @- "http://127.0.0.1:${KPORT}/v1/ops" >/dev/null
printf 'dummy-k9a-arg-K9A-SMOKE\n' | "$CL" "$KPORT" call agent-1 pay 127.0.0.1:9 POST /v1/pay >"$KD/c1"
grep -qx pending "$KD/c1"
BASE_LEN="$(audit_len)"
cp "$KST" "$KD/snap"
# K9b: 逆の役割の資格でも、監査だけが 1 件増える
n=0
for route in secrets ops requests/1/decide; do
  case "$route" in
    secrets) other="$KAPP"; payload=$'api/demo\ndummy-k9a-secret-replacement\n' ;;
    ops) other="$KAPP"; payload=$'newop\n1\n127.0.0.1:9\nPOST\n/v1/pay\napi/demo\n3\nyes\n' ;;
    requests/1/decide) other="$REGISTRATION"; payload=$'allow\nalice\n' ;;
  esac
  for kind in missing wrong other; do
    {
      if [ "$kind" = wrong ]; then printf 'dummy-k9a-wrong-cred-%011d\n' 7; fi
      if [ "$kind" = other ]; then cat "$other"; printf '\n'; fi
      printf '%s' "$payload"
    } | curl -sS -o "$KD/r_deny" -w '%{http_code}\n' --data-binary @- "http://127.0.0.1:${KPORT}/v1/$route" | grep -qx 403
    grep -qx approval_required "$KD/r_deny"
    cat "$KD/r_deny" >>"$KD/r_denials"
    n=$((n + 1))
    [ "$(audit_len)" = "$((BASE_LEN + n))" ] || { echo "試みの記録が 1 件ずつ増えていない: $route $kind" >&2; exit 1; }
    kura_state_parts "$KD/snap" "$KST" audit_changed
    cp "$KST" "$KD/snap"
  done
done
"$CL" "$KPORT" requests >"$KD/c2"
"$CL" "$KPORT" status 1 | grep -qx pending
"$CL" "$KPORT" audit | sed -n '5p' | grep -qx intact
# 連続試み: 記録は上限（64）+ suppressed の 65 件で止まり、以降は状態ファイルも変わらない
for i in $(seq 1 90); do
  { printf 'dummy-k9a-wrong-cred-%011d\n' "$i"; printf 'allow\nalice\n'; } | curl -sS -o /dev/null -w '%{http_code}\n' --data-binary @- "http://127.0.0.1:${KPORT}/v1/requests/1/decide" | grep -qx 403
done
[ "$(audit_len)" = "$((BASE_LEN + 65))" ] || { echo "上限後の記録件数が 65 でない: $(audit_len) (基準 $BASE_LEN)" >&2; exit 1; }
cp "$KST" "$KD/full"
for i in $(seq 1 10); do
  { printf 'dummy-k9a-wrong-cred-%011d\n' 99; printf 'allow\nalice\n'; } | curl -sS -o /dev/null -w '%{http_code}\n' --data-binary @- "http://127.0.0.1:${KPORT}/v1/requests/1/decide" | grep -qx 403
done
cmp "$KST" "$KD/full"
# 上限後も、資格つきの正規の決定は従来どおり成立し、単回実行まで進める
{ cat "$KAPP"; printf '\nallow\nalice\n'; } | curl -sS -f --data-binary @- "http://127.0.0.1:${KPORT}/v1/requests/1/decide" >"$KD/r_ok"
grep -qx approved "$KD/r_ok"
"$CL" "$KPORT" audit | sed -n '5p' | grep -qx intact
# 資格の値・秘密の値・依頼の引数は、状態ファイル・サーバーの出力・応答のどこにも現れない
python3 - "$KST" "$KAPP" "$KD" <<'PYEOF3'
import glob, sys
state = open(sys.argv[1], "rb").read()
cred = open(sys.argv[2], "rb").read()
# 上限前に各経路で資格なし・誤資格・別役割の資格を 1 回ずつ試した。
before_limit = open(sys.argv[3] + "/snap", "rb").read()
for tag in (b"denied:put_secret", b"denied:register_op", b"denied:decide"):
    assert before_limit.count(tag) == 3, tag
assert before_limit.count(b"denied_attempt") == 9
assert before_limit.count(b"unauthenticated") == 9
assert cred not in state, "資格の値が状態ファイルにある"
blobs = [state] + [open(f, "rb").read() for f in glob.glob(sys.argv[3] + "/r_*") + glob.glob(sys.argv[3] + "/srv.*") + glob.glob(sys.argv[3] + "/c*")]
for needle in (b"dummy-k9a-wrong-cred", b"dummy-k9a-secret", b"dummy-k9a-arg", b"dummy-k9a-approval", b"dummy-registration-"):
    for blob in blobs:
        assert needle not in blob, needle
PYEOF3
# 再起動後の復元: 記録つきの状態を読み込め、件数・完全性が保たれる
FINAL_LEN="$(audit_len)"
kill "$SRV_PID" 2>/dev/null || true
wait "$SRV_PID" 2>/dev/null || true
start_k9a
[ "$(audit_len)" = "$FINAL_LEN" ] || { echo "再起動後の監査件数が変わった" >&2; exit 1; }
"$CL" "$KPORT" audit | sed -n '5p' | grep -qx intact
"$CL" "$KPORT" status 1 | grep -qx approved
kill "$SRV_PID" 2>/dev/null || true
wait "$SRV_PID" 2>/dev/null || true
echo "K9a 実バイナリの一周も通った"

echo "== 30. K10b 署名つき確認点の運用経路: 実行試験と実バイナリ一周"
KURA_TMP_H="$KURA_TMP_G/k10b"; mkdir -p "$KURA_TMP_H"
KURA_TEST_DIR="$KURA_TMP_H" "$SIGIL" --root . --allow random --allow clock --allow env.get=KURA_TEST_DIR --allow net.client=127.0.0.1:9 --allow fs.read="$KURA_TMP_H" --allow fs.write="$KURA_TMP_H" tests/checkpoint_k10b.sigil
echo "K10b 実行試験も全て通った"
KB="$KURA_TMP_G/k10b_bin"; mkdir -p "$KB"
BST="$KB/state"; BKEK="$KB/kek"; BREG="$KB/reg"; BAPP="$KB/app"; BSK="$KB/sign.key"; BPUB="$KB/sign.pub"
BCP_G="$KB/gate.cp"; BCP_A="$KB/approval.cp"
(umask 077; head -c 32 /dev/urandom > "$BKEK")
(umask 077; printf 'dummy-k10b-bin-reg-%013d' 1 > "$BREG")
(umask 077; printf 'dummy-k10b-bin-app-%013d' 2 > "$BAPP")
(umask 077; printf 'dummy-k10b-bin-sk--%013d' 3 > "$BSK")
"$K" init "$BST" "$BKEK" 600 >/dev/null
printf 'dummy-k10b-bin-secret\n' | "$K" put "$BST" "$BKEK" api/demo >/dev/null
printf 'ping\n1\n127.0.0.1:9\nPOST\n/v1/ping\napi/demo\n5\nno\n' | "$K" register "$BST" "$BKEK" >/dev/null
printf 'pay\n1\n127.0.0.1:9\nPOST\n/v1/pay\napi/demo\n5\nyes\n' | "$K" register "$BST" "$BKEK" >/dev/null
printf 'dummy-k10b-bin-arg1\n' | "$K" call "$BST" "$BKEK" agent-1 ping 127.0.0.1:9 POST /v1/ping >/dev/null 2>&1 || true
printf 'dummy-k10b-bin-arg2\n' | "$K" call "$BST" "$BKEK" agent-1 pay 127.0.0.1:9 POST /v1/pay >/dev/null
"$K" decide "$BST" "$BKEK" 1 allow alice >/dev/null
"$K" checkpoint pubkey "$BSK" "$BPUB" >"$KB/o_pk"
grep -qx ok "$KB/o_pk"
[ "$(stat -c %a "$BPUB")" = "600" ] || { echo "公開鍵ファイルの権限が 0600 でない" >&2; exit 1; }
# シンボリックリンクの署名鍵は拒否する
ln -s "$BSK" "$KB/sign_link.key"
if "$K" checkpoint issue "$BST" "$BKEK" "$KB/sign_link.key" gate "$BCP_G" "$BREG" "$BAPP" >"$KB/o_sym" 2>&1; then echo "symlink 署名鍵が成功した" >&2; exit 1; fi
grep -qx symlink_refused "$KB/o_sym"
# 操作ゲート・承認の両確認点を発行し、0600 と exact 検証を確認
BG_LEN="$("$K" audit "$BST" "$BKEK" | sed -n '2p')"
BA_LEN="$("$K" audit "$BST" "$BKEK" | sed -n '4p')"
[ "$BG_LEN" -gt 0 ] && [ "$BA_LEN" -eq 2 ]
"$K" checkpoint issue "$BST" "$BKEK" "$BSK" gate "$BCP_G" "$BREG" "$BAPP" >"$KB/o_ig"
[ "$(cat "$KB/o_ig")" = "$(printf 'ok\n%s' "$BG_LEN")" ]
[ "$(stat -c %a "$BCP_G")" = "600" ] || { echo "確認点ファイル(gate)の権限が 0600 でない" >&2; exit 1; }
"$K" checkpoint issue "$BST" "$BKEK" "$BSK" approval "$BCP_A" "$BREG" "$BAPP" >"$KB/o_ia"
[ "$(cat "$KB/o_ia")" = "$(printf 'ok\n%s' "$BA_LEN")" ]
[ "$(stat -c %a "$BCP_A")" = "600" ] || { echo "確認点ファイル(approval)の権限が 0600 でない" >&2; exit 1; }
"$K" checkpoint verify "$BST" "$BKEK" "$BPUB" gate "$BCP_G" >"$KB/o_vg"
[ "$(cat "$KB/o_vg")" = "$(printf 'ok\nverified\n%s' "$BG_LEN")" ]
"$K" checkpoint verify "$BST" "$BKEK" "$BPUB" approval "$BCP_A" >"$KB/o_va"
[ "$(cat "$KB/o_va")" = "$(printf 'ok\nverified\n%s' "$BA_LEN")" ]
# 排他ロック保持中の checkpoint issue は busy で拒否される
if flock -x "$KB/.state.lock" "$K" checkpoint issue "$BST" "$BKEK" "$BSK" gate "$BCP_G" "$BREG" "$BAPP" >"$KB/o_busy" 2>&1; then echo "ロック保持中の checkpoint issue が成功した" >&2; exit 1; fi
grep -qx busy "$KB/o_busy"
# エージェント向けクライアントには checkpoint コマンドが無い（使い方の誤り 2）
set +e
"$CL" 1 checkpoint >"$KB/o_cl" 2>&1
rc=$?
set -e
[ "$rc" = 2 ] || { echo "クライアントの checkpoint の終了コードが 2 でない: $rc" >&2; exit 1; }
grep -qx usage "$KB/o_cl"
# 確認点ファイル・公開鍵ファイル・標準出力に秘密・資格・署名鍵が含まれない
if grep -q 'dummy-k10b-bin-' "$BCP_G" "$BCP_A" "$BPUB" "$KB"/o_*; then echo "秘密・資格・署名鍵が確認点または出力に現れた" >&2; exit 1; fi
echo "K10b 実バイナリの一周も通った"

echo "== 31. K11a KEK 更新の核: 実行試験と実バイナリ一周"
KURA_TMP_I="$KURA_TMP_G/k11a"; mkdir -p "$KURA_TMP_I"
KURA_TEST_DIR="$KURA_TMP_I" "$SIGIL" --root . --allow random --allow clock --allow env.get=KURA_TEST_DIR --allow net.server=127.0.0.1:* --allow net.client=127.0.0.1:* --allow fs.read="$KURA_TMP_I" --allow fs.write="$KURA_TMP_I" tests/kek_rotation_k11a.sigil
echo "K11a 実行試験も全て通った"
KR="$KURA_TMP_G/k11a_bin"; mkdir -p "$KR/stdir"
RST="$KR/stdir/state"; RKEK1="$KR/kek1"; RKEK2="$KR/kek2"; RREG="$KR/reg"; RAPP="$KR/app"; RSK="$KR/sign.key"; RPUB="$KR/sign.pub"
RCP_G="$KR/gate.cp"; RCP_A="$KR/approval.cp"
(umask 077; head -c 32 /dev/urandom > "$RKEK1")
(umask 077; head -c 32 /dev/urandom > "$RKEK2")
(umask 077; printf 'dummy-k11a-bin-reg-%013d' 1 > "$RREG")
(umask 077; printf 'dummy-k11a-bin-app-%013d' 2 > "$RAPP")
(umask 077; printf 'dummy-k11a-bin-sk--%013d' 3 > "$RSK")
"$K" init "$RST" "$RKEK1" 600 >/dev/null
printf 'dummy-k11a-bin-secret-VAL\n' | "$K" put "$RST" "$RKEK1" api/demo >/dev/null
printf 'pay\n1\n127.0.0.1:9\nPOST\n/v1/pay\napi/demo\n5\nyes\n' | "$K" register "$RST" "$RKEK1" >/dev/null
printf 'dummy-k11a-bin-arg1\n' | "$K" call "$RST" "$RKEK1" agent-1 pay 127.0.0.1:9 POST /v1/pay >/dev/null
"$K" decide "$RST" "$RKEK1" 1 allow alice >/dev/null
"$K" checkpoint pubkey "$RSK" "$RPUB" >/dev/null
"$K" checkpoint issue "$RST" "$RKEK1" "$RSK" gate "$RCP_G" "$RREG" "$RAPP" >/dev/null
"$K" checkpoint issue "$RST" "$RKEK1" "$RSK" approval "$RCP_A" "$RREG" "$RAPP" >/dev/null
cp "$RST" "$KR/state.orig"
# シンボリックリンクの旧鍵・新鍵は拒否する
ln -s "$RKEK1" "$KR/old_link.kek"
ln -s "$RKEK2" "$KR/new_link.kek"
if "$K" rotate-kek "$RST" "$KR/old_link.kek" "$RKEK2" >"$KR/o_sym_old" 2>&1; then echo "symlink 旧鍵が成功した" >&2; exit 1; fi
grep -qx symlink_refused "$KR/o_sym_old"
if "$K" rotate-kek "$RST" "$RKEK1" "$KR/new_link.kek" >"$KR/o_sym_new" 2>&1; then echo "symlink 新鍵が成功した" >&2; exit 1; fi
grep -qx symlink_refused "$KR/o_sym_new"
# 排他ロック保持中（flock）の rotate-kek は busy で拒否される
if flock -x "$KR/stdir/.state.lock" "$K" rotate-kek "$RST" "$RKEK1" "$RKEK2" >"$KR/o_busy" 2>&1; then echo "ロック保持中の rotate-kek が成功した" >&2; exit 1; fi
grep -qx busy "$KR/o_busy"
# 常駐サーバー稼働中もロック競合（busy）で拒否される
"$SRV" "$RST" "$RKEK1" "$RREG" "$RAPP" 127.0.0.1 0 >"$KR/srv.out" 2>"$KR/srv.err" &
SRV_PID=$!
RPORT=""
for _ in $(seq 1 50); do
  if [ "$(wc -l < "$KR/srv.out")" -ge 2 ]; then RPORT="$(sed -n '2p' "$KR/srv.out")"; break; fi
  sleep 0.1
done
[ -n "$RPORT" ] || { echo "K11a サーバーの待ち受けポートが取得できない" >&2; exit 1; }
if "$K" rotate-kek "$RST" "$RKEK1" "$RKEK2" >"$KR/o_srv_busy" 2>&1; then echo "サーバー稼働中の rotate-kek が成功した" >&2; exit 1; fi
grep -qx busy "$KR/o_srv_busy"
kill "$SRV_PID" 2>/dev/null || true
wait "$SRV_PID" 2>/dev/null || true
# 保存失敗（状態ディレクトリを読み取り専用化）時は io で拒否され、元の状態像が壊れず旧 KEK で開ける
chmod 0500 "$KR/stdir"
if "$K" rotate-kek "$RST" "$RKEK1" "$RKEK2" >"$KR/o_ro" 2>&1; then chmod 0700 "$KR/stdir"; echo "保存不能ディレクトリでの rotate-kek が成功した" >&2; exit 1; fi
chmod 0700 "$KR/stdir"
grep -qx io "$KR/o_ro"
cmp "$RST" "$KR/state.orig"
"$K" audit "$RST" "$RKEK1" >/dev/null
# 正規の KEK 更新（登録資格・承認資格・署名鍵つき）
"$K" rotate-kek "$RST" "$RKEK1" "$RKEK2" "$RREG" "$RAPP" "$RSK" >"$KR/o_rot"
grep -qx ok "$KR/o_rot"
[ "$(stat -c %a "$RST")" = "600" ] || { echo "KEK 更新後の状態ファイルの権限が 0600 でない" >&2; exit 1; }
# 旧 KEK は拒否、新 KEK で開けて監査・要求要約・確認点が保たれる
if "$K" audit "$RST" "$RKEK1" >"$KR/o_old_aud" 2>&1; then echo "更新後に旧 KEK で開けた" >&2; exit 1; fi
grep -qx bad_state_file "$KR/o_old_aud"
"$K" audit "$RST" "$RKEK2" >"$KR/o_new_aud"
[ "$(cat "$KR/o_new_aud")" = "$(printf 'ok\n1\nintact\n3\nintact')" ]
"$K" status "$RST" "$RKEK2" 1 >"$KR/o_st1"
grep -qx approved "$KR/o_st1"
"$K" checkpoint verify "$RST" "$RKEK2" "$RPUB" gate "$RCP_G" >"$KR/o_vg"
[ "$(cat "$KR/o_vg")" = "$(printf 'ok\nverified\n1')" ]
if "$K" checkpoint verify "$RST" "$RKEK2" "$RPUB" approval "$RCP_A" >"$KR/o_va_old" 2>&1; then echo "更新前の承認確認点が exact 検証を通った" >&2; exit 1; fi
grep -qx stale_checkpoint "$KR/o_va_old"
"$K" checkpoint issue "$RST" "$RKEK2" "$RSK" approval "$RCP_A" "$RREG" "$RAPP" >"$KR/o_ia"
[ "$(cat "$KR/o_ia")" = "$(printf 'ok\n3')" ]
"$K" checkpoint verify "$RST" "$RKEK2" "$RPUB" approval "$RCP_A" >"$KR/o_va"
[ "$(cat "$KR/o_va")" = "$(printf 'ok\nverified\n3')" ]
# エージェント向けクライアントには rotate-kek コマンドが無く、サーバー・クライアントの本文にも更新経路が無い
set +e
"$CL" 1 rotate-kek >"$KR/o_cl" 2>&1
rc=$?
set -e
[ "$rc" = 2 ] || { echo "クライアントの rotate-kek の終了コードが 2 でない: $rc" >&2; exit 1; }
grep -qx usage "$KR/o_cl"
if grep -qE 'rotate-kek|rotate_kek' kura/server.sigil kura/server_main.sigil kura/client.sigil kura/client_main.sigil; then
  echo "サーバーまたはクライアントに KEK 更新経路が現れた" >&2; exit 1
fi
# 状態像・確認点・標準出力に秘密・旧鍵・新鍵・鍵のハッシュが含まれない
python3 - "$RST" "$RKEK1" "$RKEK2" "$KR" "$RCP_G" "$RCP_A" <<'PYEOF4'
import glob, hashlib, sys
state = open(sys.argv[1], "rb").read()
k1 = open(sys.argv[2], "rb").read()
k2 = open(sys.argv[3], "rb").read()
blobs = [state, open(sys.argv[5], "rb").read(), open(sys.argv[6], "rb").read()] + [open(f, "rb").read() for f in glob.glob(sys.argv[4] + "/o_*")]
for needle in (b"dummy-k11a-bin-", k1, k2, hashlib.sha256(k1).digest(), hashlib.sha256(k2).digest()):
    for blob in blobs:
        assert needle not in blob, "漏えい検出"
assert b"admin:rotate_kek" in state
PYEOF4
echo "K11a 実バイナリの一周も通った"

echo "== 32. K11b 登録資格・承認資格・署名鍵の更新と失効の核: 実行試験と実バイナリ一周"
KURA_TMP_J="$KURA_TMP_G/k11b"; mkdir -p "$KURA_TMP_J"
KURA_TEST_DIR="$KURA_TMP_J" "$SIGIL" --root . --allow random --allow clock --allow env.get=KURA_TEST_DIR --allow net.server=127.0.0.1:* --allow net.client=127.0.0.1:* --allow fs.read="$KURA_TMP_J" --allow fs.write="$KURA_TMP_J" tests/credential_rotation_k11b.sigil
echo "K11b 実行試験も全て通った"
KC="$KURA_TMP_G/k11b_bin"; mkdir -p "$KC/stdir"
CST="$KC/stdir/state"; CKEK="$KC/kek"
CREG1="$KC/reg1"; CREG2="$KC/reg2"; CAPP1="$KC/app1"; CAPP2="$KC/app2"
CSK1="$KC/sk1"; CSK2="$KC/sk2"; CPUB1="$KC/pub1"; CPUB2="$KC/pub2"
CCP_G="$KC/gate.cp"; CCP_G_OLD="$KC/gate_old.cp"; CCP_A="$KC/approval.cp"
(umask 077; head -c 32 /dev/urandom > "$CKEK")
(umask 077; printf 'dummy-k11b-bin-rg1-%013d' 1 > "$CREG1")
(umask 077; printf 'dummy-k11b-bin-rg2-%013d' 2 > "$CREG2")
(umask 077; printf 'dummy-k11b-bin-ap1-%013d' 3 > "$CAPP1")
(umask 077; printf 'dummy-k11b-bin-ap2-%013d' 4 > "$CAPP2")
(umask 077; printf 'dummy-k11b-bin-sk1-%013d' 5 > "$CSK1")
(umask 077; printf 'dummy-k11b-bin-sk2-%013d' 6 > "$CSK2")
"$K" init "$CST" "$CKEK" 600 >/dev/null
printf 'dummy-k11b-bin-secret-VAL\n' | "$K" put "$CST" "$CKEK" api/demo >/dev/null
printf 'pay\n1\n127.0.0.1:9\nPOST\n/v1/pay\napi/demo\n5\nyes\n' | "$K" register "$CST" "$CKEK" >/dev/null
printf 'dummy-k11b-bin-arg1\n' | "$K" call "$CST" "$CKEK" agent-1 pay 127.0.0.1:9 POST /v1/pay >/dev/null
"$K" decide "$CST" "$CKEK" 1 allow alice >/dev/null
"$K" checkpoint pubkey "$CSK1" "$CPUB1" >/dev/null
"$K" checkpoint issue "$CST" "$CKEK" "$CSK1" gate "$CCP_G" "$CREG1" "$CAPP1" >/dev/null
"$K" checkpoint issue "$CST" "$CKEK" "$CSK1" gate "$CCP_G_OLD" "$CREG1" "$CAPP1" >/dev/null
"$K" checkpoint issue "$CST" "$CKEK" "$CSK1" approval "$CCP_A" "$CREG1" "$CAPP1" >/dev/null
cp "$CST" "$KC/state.orig"
# シンボリックリンクの資格・署名鍵・引き継ぎ確認点は拒否する
ln -s "$CREG2" "$KC/reg2_link"
ln -s "$CSK2" "$KC/sk2_link"
ln -s "$CCP_G" "$KC/cp_link"
if "$K" rotate-credentials "$CST" "$CKEK" "$CREG1" "$KC/reg2_link" "$CAPP1" "$CAPP2" >"$KC/o_sym_reg" 2>&1; then echo "symlink 新登録資格が成功した" >&2; exit 1; fi
grep -qx symlink_refused "$KC/o_sym_reg"
if "$K" rotate-signing-key "$CST" "$CKEK" "$CSK1" "$KC/sk2_link" "$CPUB2" >"$KC/o_sym_sk" 2>&1; then echo "symlink 新署名鍵が成功した" >&2; exit 1; fi
grep -qx symlink_refused "$KC/o_sym_sk"
if "$K" rotate-signing-key "$CST" "$CKEK" "$CSK1" "$CSK2" "$CPUB2" --gate "$KC/cp_link" >"$KC/o_sym_cp" 2>&1; then echo "symlink 引き継ぎ確認点が成功した" >&2; exit 1; fi
grep -qx symlink_refused "$KC/o_sym_cp"
# 排他ロック保持中（flock）の rotate-credentials / rotate-signing-key は busy で拒否される
if flock -x "$KC/stdir/.state.lock" "$K" rotate-credentials "$CST" "$CKEK" "$CREG1" "$CREG2" "$CAPP1" "$CAPP2" >"$KC/o_busy_cred" 2>&1; then echo "ロック保持中の rotate-credentials が成功した" >&2; exit 1; fi
grep -qx busy "$KC/o_busy_cred"
if flock -x "$KC/stdir/.state.lock" "$K" rotate-signing-key "$CST" "$CKEK" "$CSK1" "$CSK2" "$CPUB2" >"$KC/o_busy_sk" 2>&1; then echo "ロック保持中の rotate-signing-key が成功した" >&2; exit 1; fi
grep -qx busy "$KC/o_busy_sk"
# 常駐サーバー稼働中もロック競合（busy）で拒否される
"$SRV" "$CST" "$CKEK" "$CREG1" "$CAPP1" 127.0.0.1 0 >"$KC/srv1.out" 2>"$KC/srv1.err" &
SRV1_PID=$!
CPORT1=""
for _ in $(seq 1 50); do
  if [ "$(wc -l < "$KC/srv1.out")" -ge 2 ]; then CPORT1="$(sed -n '2p' "$KC/srv1.out")"; break; fi
  sleep 0.1
done
[ -n "$CPORT1" ] || { echo "K11b サーバー(旧資格)の待ち受けポートが取得できない" >&2; exit 1; }
if "$K" rotate-credentials "$CST" "$CKEK" "$CREG1" "$CREG2" "$CAPP1" "$CAPP2" >"$KC/o_srv_busy_c" 2>&1; then echo "サーバー稼働中の rotate-credentials が成功した" >&2; exit 1; fi
grep -qx busy "$KC/o_srv_busy_c"
if "$K" rotate-signing-key "$CST" "$CKEK" "$CSK1" "$CSK2" "$CPUB2" >"$KC/o_srv_busy_s" 2>&1; then echo "サーバー稼働中の rotate-signing-key が成功した" >&2; exit 1; fi
grep -qx busy "$KC/o_srv_busy_s"
kill "$SRV1_PID" 2>/dev/null || true
wait "$SRV1_PID" 2>/dev/null || true
# 保存失敗（状態ディレクトリを読み取り専用化）時は io で拒否され、元の状態像が壊れない
chmod 0500 "$KC/stdir"
if "$K" rotate-credentials "$CST" "$CKEK" "$CREG1" "$CREG2" "$CAPP1" "$CAPP2" >"$KC/o_ro_c" 2>&1; then chmod 0700 "$KC/stdir"; echo "保存不能ディレクトリでの rotate-credentials が成功した" >&2; exit 1; fi
chmod 0700 "$KC/stdir"
grep -qx io "$KC/o_ro_c"
cmp "$CST" "$KC/state.orig"
# 正規の資格更新（署名鍵との分離検査つき）
"$K" rotate-credentials "$CST" "$CKEK" "$CREG1" "$CREG2" "$CAPP1" "$CAPP2" "$CSK1" >"$KC/o_rot_c"
grep -qx ok "$KC/o_rot_c"
[ "$(stat -c %a "$CST")" = "600" ] || { echo "資格更新後の状態ファイルの権限が 0600 でない" >&2; exit 1; }
# 更新後: 旧資格ファイルでの常駐サーバー起動は credential_mismatch で拒否される
if "$SRV" "$CST" "$CKEK" "$CREG1" "$CAPP1" 127.0.0.1 0 >"$KC/o_srv_old" 2>&1; then echo "旧資格で常駐サーバーが起動した" >&2; exit 1; fi
grep -qx credential_mismatch "$KC/o_srv_old"
if "$SRV" "$CST" "$CKEK" "$CREG1" "$CAPP2" 127.0.0.1 0 >"$KC/o_srv_mix" 2>&1; then echo "片方旧資格で常駐サーバーが起動した" >&2; exit 1; fi
grep -qx credential_mismatch "$KC/o_srv_mix"
# 新資格で常駐サーバーを起動し、旧資格の登録・決定が 403（K9a 記録つき）で拒否され新資格でのみ通ることを確認
"$SRV" "$CST" "$CKEK" "$CREG2" "$CAPP2" 127.0.0.1 0 >"$KC/srv2.out" 2>"$KC/srv2.err" &
SRV2_PID=$!
CPORT2=""
for _ in $(seq 1 50); do
  if [ "$(wc -l < "$KC/srv2.out")" -ge 2 ]; then CPORT2="$(sed -n '2p' "$KC/srv2.out")"; break; fi
  sleep 0.1
done
[ -n "$CPORT2" ] || { echo "K11b サーバー(新資格)の待ち受けポートが取得できない" >&2; exit 1; }
printf 'dummy-k11b-bin-arg2\n' | "$CL" "$CPORT2" call agent-1 pay 127.0.0.1:9 POST /v1/pay >"$KC/o_cl_call"
grep -qx pending "$KC/o_cl_call"
OLD_REG_CODE="$({ cat "$CREG1" && printf '\napi/old-denied\ndummy-k11b-bin-denied\n'; } | curl -s -o "$KC/o_old_reg" -w '%{http_code}' --noproxy '*' --data-binary @- "http://127.0.0.1:${CPORT2}/v1/secrets")"
[ "$OLD_REG_CODE" = "403" ] || { echo "旧登録資格が 403 で拒否されなかった: $OLD_REG_CODE" >&2; exit 1; }
grep -qx approval_required "$KC/o_old_reg"
OLD_APP_CODE="$({ cat "$CAPP1" && printf '\nallow\nalice\n'; } | curl -s -o "$KC/o_old_app" -w '%{http_code}' --noproxy '*' --data-binary @- "http://127.0.0.1:${CPORT2}/v1/requests/2/decide")"
[ "$OLD_APP_CODE" = "403" ] || { echo "旧承認資格が 403 で拒否されなかった: $OLD_APP_CODE" >&2; exit 1; }
grep -qx approval_required "$KC/o_old_app"
NEW_REG_CODE="$({ cat "$CREG2" && printf '\napi/new-ok\ndummy-k11b-bin-secret-NEW\n'; } | curl -s -o "$KC/o_new_reg" -w '%{http_code}' --noproxy '*' --data-binary @- "http://127.0.0.1:${CPORT2}/v1/secrets")"
[ "$NEW_REG_CODE" = "200" ] || { echo "新登録資格が 200 で通らなかった: $NEW_REG_CODE" >&2; exit 1; }
grep -qx ok "$KC/o_new_reg"
NEW_APP_CODE="$({ cat "$CAPP2" && printf '\nallow\nalice\n'; } | curl -s -o "$KC/o_new_app" -w '%{http_code}' --noproxy '*' --data-binary @- "http://127.0.0.1:${CPORT2}/v1/requests/2/decide")"
[ "$NEW_APP_CODE" = "200" ] || { echo "新承認資格が 200 で通らなかった: $NEW_APP_CODE" >&2; exit 1; }
grep -qx approved "$KC/o_new_app"
kill "$SRV2_PID" 2>/dev/null || true
wait "$SRV2_PID" 2>/dev/null || true
# 正規の署名鍵更新（新資格との分離検査 + gate/approval 両確認点の引き継ぎ再発行）
"$K" rotate-signing-key "$CST" "$CKEK" "$CSK1" "$CSK2" "$CPUB2" "$CREG2" "$CAPP2" --gate "$CCP_G" --approval "$CCP_A" >"$KC/o_rot_s"
grep -qx ok "$KC/o_rot_s"
[ "$(stat -c %a "$CST")" = "600" ] || { echo "署名鍵更新後の状態ファイルの権限が 0600 でない" >&2; exit 1; }
[ "$(stat -c %a "$CPUB2")" = "600" ] || { echo "新公開鍵ファイルの権限が 0600 でない" >&2; exit 1; }
[ "$(stat -c %a "$CCP_G")" = "600" ] || { echo "引き継ぎ gate 確認点の権限が 0600 でない" >&2; exit 1; }
[ "$(stat -c %a "$CCP_A")" = "600" ] || { echo "引き継ぎ approval 確認点の権限が 0600 でない" >&2; exit 1; }
# 旧署名鍵での checkpoint issue は signing_key_mismatch で拒否される
if "$K" checkpoint issue "$CST" "$CKEK" "$CSK1" gate "$CCP_G" >"$KC/o_old_sk_issue" 2>&1; then echo "旧署名鍵で checkpoint issue が成功した" >&2; exit 1; fi
grep -qx signing_key_mismatch "$KC/o_old_sk_issue"
# 引き継いだ gate 確認点は新公開鍵で検証を通り、旧公開鍵で発行済みの確認点も旧公開鍵で検証を通る
CG_LEN="$("$K" audit "$CST" "$CKEK" | sed -n '2p')"
CA_LEN="$("$K" audit "$CST" "$CKEK" | sed -n '4p')"
"$K" checkpoint issue "$CST" "$CKEK" "$CSK2" gate "$CCP_G" "$CREG2" "$CAPP2" >"$KC/o_ig2"
[ "$(cat "$KC/o_ig2")" = "$(printf 'ok\n%s' "$CG_LEN")" ]
"$K" checkpoint verify "$CST" "$CKEK" "$CPUB2" gate "$CCP_G" >"$KC/o_vg2"
[ "$(cat "$KC/o_vg2")" = "$(printf 'ok\nverified\n%s' "$CG_LEN")" ]
"$K" checkpoint verify "$CST" "$CKEK" "$CPUB1" gate "$CCP_G_OLD" >"$KC/o_vg_old" || grep -qx stale_checkpoint "$KC/o_vg_old"
# 引き継いだ approval 確認点は更新・K9a 記録分だけ古いため stale_checkpoint -> 新署名鍵で再発行して新公開鍵で検証を通る
if "$K" checkpoint verify "$CST" "$CKEK" "$CPUB2" approval "$CCP_A" >"$KC/o_va_stale" 2>&1; then echo "古い approval 確認点が exact 検証を通った" >&2; exit 1; fi
grep -qx stale_checkpoint "$KC/o_va_stale"
"$K" checkpoint issue "$CST" "$CKEK" "$CSK2" approval "$CCP_A" "$CREG2" "$CAPP2" >"$KC/o_ia2"
[ "$(cat "$KC/o_ia2")" = "$(printf 'ok\n%s' "$CA_LEN")" ]
"$K" checkpoint verify "$CST" "$CKEK" "$CPUB2" approval "$CCP_A" >"$KC/o_va2"
[ "$(cat "$KC/o_va2")" = "$(printf 'ok\nverified\n%s' "$CA_LEN")" ]
# エージェント向けクライアントには資格・署名鍵更新コマンドが無く、サーバー・クライアントの本文にも更新経路が無い
for cmd in rotate-credentials rotate-signing-key; do
  set +e
  "$CL" 1 "$cmd" >"$KC/o_cl_${cmd}" 2>&1
  rc=$?
  set -e
  [ "$rc" = 2 ] || { echo "クライアントの $cmd の終了コードが 2 でない: $rc" >&2; exit 1; }
  grep -qx usage "$KC/o_cl_${cmd}"
done
if grep -qE 'rotate-credentials|rotate_credentials|rotate-signing-key|rotate_signing_key' kura/server.sigil kura/server_main.sigil kura/client.sigil kura/client_main.sigil; then
  echo "サーバーまたはクライアントに資格・署名鍵更新経路が現れた" >&2; exit 1
fi
# 状態像・確認点・公開鍵・標準出力に秘密・資格・署名鍵・KEK の値が含まれない
python3 - "$CST" "$CKEK" "$CREG1" "$CREG2" "$CAPP1" "$CAPP2" "$CSK1" "$CSK2" "$KC" "$CPUB1" "$CPUB2" "$CCP_G" "$CCP_A" <<'PYEOF5'
import glob, sys
state = open(sys.argv[1], "rb").read()
secrets = [
    b"dummy-k11b-bin-secret-",
    b"dummy-k11b-bin-denied",
    open(sys.argv[2], "rb").read(),
    open(sys.argv[3], "rb").read(),
    open(sys.argv[4], "rb").read(),
    open(sys.argv[5], "rb").read(),
    open(sys.argv[6], "rb").read(),
    open(sys.argv[7], "rb").read(),
    open(sys.argv[8], "rb").read(),
]
blobs = [
    state,
    open(sys.argv[10], "rb").read(),
    open(sys.argv[11], "rb").read(),
    open(sys.argv[12], "rb").read(),
    open(sys.argv[13], "rb").read(),
] + [open(f, "rb").read() for f in glob.glob(sys.argv[9] + "/o_*")]
for needle in secrets:
    for blob in blobs:
        assert needle not in blob, "漏えい検出"
assert b"admin:rotate_credentials" in state
assert b"admin:rotate_signing_key" in state
PYEOF5
echo "K11b 実バイナリの一周も通った"

echo "== 33. K12a バックアップ・復元の核: 実行試験と実バイナリ一周"
KURA_TMP_K="$KURA_TMP_G/k12a"; mkdir -p "$KURA_TMP_K"
KURA_TEST_DIR="$KURA_TMP_K" "$SIGIL" --root . --allow random --allow clock --allow env.get=KURA_TEST_DIR --allow net.server=127.0.0.1:* --allow net.client=127.0.0.1:* --allow fs.read="$KURA_TMP_K" --allow fs.write="$KURA_TMP_K" tests/backup_restore_k12a.sigil
echo "K12a 実行試験も全て通った"
KD="$KURA_TMP_G/k12a_bin"; mkdir -p "$KD/stdir" "$KD/rdir"
DST="$KD/stdir/state"; DKEK="$KD/kek"; DKEK2="$KD/kek2"; DREG="$KD/reg"; DAPP="$KD/app"; DSK="$KD/sk"; DPUB="$KD/pub"
DCP_G="$KD/gate.cp"; DCP_A="$KD/approval.cp"; DBK="$KD/backup.bin"; DRST="$KD/rdir/restored"
(umask 077; head -c 32 /dev/urandom > "$DKEK")
(umask 077; head -c 32 /dev/urandom > "$DKEK2")
(umask 077; printf 'dummy-k12a-bin-reg-%013d' 1 > "$DREG")
(umask 077; printf 'dummy-k12a-bin-app-%013d' 2 > "$DAPP")
(umask 077; printf 'dummy-k12a-bin-sk--%013d' 3 > "$DSK")
"$K" init "$DST" "$DKEK" 600 >/dev/null
printf 'dummy-k12a-bin-secret-VAL\n' | "$K" put "$DST" "$DKEK" api/demo >/dev/null
printf 'pay\n1\n127.0.0.1:9\nPOST\n/v1/pay\napi/demo\n5\nyes\n' | "$K" register "$DST" "$DKEK" >/dev/null
printf 'dummy-k12a-bin-arg1\n' | "$K" call "$DST" "$DKEK" agent-1 pay 127.0.0.1:9 POST /v1/pay >/dev/null
"$K" decide "$DST" "$DKEK" 1 allow alice >/dev/null
"$K" checkpoint pubkey "$DSK" "$DPUB" >/dev/null
"$K" checkpoint issue "$DST" "$DKEK" "$DSK" gate "$DCP_G" >/dev/null
"$K" checkpoint issue "$DST" "$DKEK" "$DSK" approval "$DCP_A" >/dev/null
cp "$DST" "$KD/state.orig"
# 書き出し: 成功は ok だけ・0600・同じ像・元の状態像は変わらない・既存ファイルは上書きしない
"$K" backup "$DST" "$DKEK" "$DBK" >"$KD/o_bk"
[ "$(cat "$KD/o_bk")" = "ok" ] || { echo "backup の出力が ok だけでない" >&2; exit 1; }
[ "$(stat -c %a "$DBK")" = "600" ] || { echo "バックアップの権限が 0600 でない" >&2; exit 1; }
cmp "$DST" "$DBK"
cmp "$DST" "$KD/state.orig"
if "$K" backup "$DST" "$DKEK" "$DBK" >"$KD/o_bk_exists" 2>&1; then echo "既存のバックアップが上書きされた" >&2; exit 1; fi
grep -qx already_exists "$KD/o_bk_exists"
cmp "$DST" "$DBK"
if "$K" backup "$DST" "$DKEK2" "$KD/bk_wrongkey" >"$KD/o_bk_wk" 2>&1; then echo "誤った鍵でバックアップが成功した" >&2; exit 1; fi
[ ! -e "$KD/bk_wrongkey" ] || { echo "誤った鍵のバックアップファイルが残った" >&2; exit 1; }
# 排他ロック保持中（flock）の backup / restore は busy で拒否される
if flock -x "$KD/stdir/.state.lock" "$K" backup "$DST" "$DKEK" "$KD/bk_busy" >"$KD/o_busy_bk" 2>&1; then echo "ロック保持中の backup が成功した" >&2; exit 1; fi
grep -qx busy "$KD/o_busy_bk"
[ ! -e "$KD/bk_busy" ] || { echo "busy の backup がファイルを残した" >&2; exit 1; }
if flock -x "$KD/rdir/.restored.lock" "$K" restore "$DBK" "$DKEK" "$DRST" >"$KD/o_busy_rs" 2>&1; then echo "ロック保持中の restore が成功した" >&2; exit 1; fi
grep -qx busy "$KD/o_busy_rs"
[ ! -e "$DRST" ] || { echo "busy の restore が復元先を残した" >&2; exit 1; }
# 常駐サーバー稼働中の backup も busy で拒否される
"$SRV" "$DST" "$DKEK" "$DREG" "$DAPP" 127.0.0.1 0 >"$KD/srv.out" 2>"$KD/srv.err" &
SRVD_PID=$!
DPORT=""
for _ in $(seq 1 50); do
  if [ "$(wc -l < "$KD/srv.out")" -ge 2 ]; then DPORT="$(sed -n '2p' "$KD/srv.out")"; break; fi
  sleep 0.1
done
[ -n "$DPORT" ] || { echo "K12a サーバーの待ち受けポートが取得できない" >&2; exit 1; }
if grep -qE 'pending_export|pending-export|audit_export|audit-export|record_restore|"backup"|"restore"|kura-cli (backup|restore)' kura/server.sigil kura/server_main.sigil kura/client.sigil kura/client_main.sigil; then
  echo "サーバーまたはクライアントに承認待ち・監査書き出し・バックアップ・復元の経路が現れた" >&2; exit 1
fi
if "$K" pending-export "$DST" "$DKEK" "$KD/pending_srv" >"$KD/pending_busy" 2>&1; then exit 1; fi
grep -qx busy "$KD/pending_busy"
[ ! -e "$KD/pending_srv" ]
if "$K" audit-export "$DST" "$DKEK" "$KD/export_srv" >"$KD/export_busy" 2>&1; then exit 1; fi
grep -qx busy "$KD/export_busy"
[ ! -e "$KD/export_srv" ]
if "$K" backup "$DST" "$DKEK" "$KD/bk_srv" >"$KD/o_srv_busy" 2>&1; then echo "サーバー稼働中の backup が成功した" >&2; exit 1; fi
grep -qx busy "$KD/o_srv_busy"
kill "$SRVD_PID" 2>/dev/null || true
wait "$SRVD_PID" 2>/dev/null || true
# 復元: 新しい状態像へ（0600・既存は上書きしない）。確認点つきの復元も通る。復元像で監査確認ができる。
"$K" restore "$DBK" "$DKEK" "$DRST" --pubkey "$DPUB" --gate "$DCP_G" --approval "$DCP_A" >"$KD/o_rs"
[ "$(cat "$KD/o_rs")" = "ok" ] || { echo "restore の出力が ok だけでない" >&2; exit 1; }
[ "$(stat -c %a "$DRST")" = "600" ] || { echo "復元した状態像の権限が 0600 でない" >&2; exit 1; }
if "$K" restore "$DBK" "$DKEK" "$DRST" >"$KD/o_rs_exists" 2>&1; then echo "既存の状態像へ復元が上書きされた" >&2; exit 1; fi
grep -qx already_exists "$KD/o_rs_exists"
"$K" audit "$DRST" "$DKEK" >"$KD/o_audit"
grep -qx intact "$KD/o_audit"
# 改変・鍵不一致の復元は拒否され、復元先が残らない
python3 - "$DBK" "$KD/bk_tamper" <<'PYEOF6'
import sys
d = bytearray(open(sys.argv[1], "rb").read())
d[len(d) // 2] ^= 0xFF
open(sys.argv[2], "wb").write(bytes(d))
PYEOF6
if "$K" restore "$KD/bk_tamper" "$DKEK" "$KD/rdir/rest_tamper" >"$KD/o_tamper" 2>&1; then echo "改変したバックアップが復元された" >&2; exit 1; fi
[ ! -e "$KD/rdir/rest_tamper" ] || { echo "拒否した復元が復元先を残した" >&2; exit 1; }
if "$K" restore "$DBK" "$DKEK2" "$KD/rdir/rest_wk" >"$KD/o_rs_wk" 2>&1; then echo "誤った鍵で復元が成功した" >&2; exit 1; fi
grep -qx key_mismatch "$KD/o_rs_wk"
[ ! -e "$KD/rdir/rest_wk" ] || { echo "鍵不一致の復元が復元先を残した" >&2; exit 1; }
# 巻き戻し: 状態像を進めて確認点を取り直すと、古いバックアップの復元は拒否される
printf 'dummy-k12a-bin-arg2\n' | "$K" call "$DST" "$DKEK" agent-1 pay 127.0.0.1:9 POST /v1/pay >/dev/null
"$K" decide "$DST" "$DKEK" 2 allow alice >/dev/null
"$K" checkpoint issue "$DST" "$DKEK" "$DSK" approval "$DCP_A.new" >/dev/null
if "$K" restore "$DBK" "$DKEK" "$KD/rdir/rest_old" --pubkey "$DPUB" --approval "$DCP_A.new" >"$KD/o_old" 2>&1; then echo "古いバックアップの復元（巻き戻し）が成功した" >&2; exit 1; fi
[ ! -e "$KD/rdir/rest_old" ] || { echo "巻き戻しの拒否が復元先を残した" >&2; exit 1; }
# バックアップ・復元像・出力に秘密・鍵・資格の値が含まれない
python3 - "$DBK" "$DRST" "$DKEK" "$DREG" "$DAPP" "$DSK" "$KD" <<'PYEOF7'
import glob, sys
blobs = [open(sys.argv[1], "rb").read(), open(sys.argv[2], "rb").read()] + [open(f, "rb").read() for f in glob.glob(sys.argv[7] + "/o_*")]
needles = [b"dummy-k12a-bin-secret-", b"dummy-k12a-bin-arg"] + [open(f, "rb").read() for f in sys.argv[3:7]]
for n in needles:
    for b in blobs:
        assert n not in b, "漏えい検出"
assert b"admin:restore" in blobs[1]
assert b"admin:restore" not in blobs[0]
PYEOF7
echo "K12a 実バイナリの一周も通った"

echo "== 34. K13a 監査記録の書き出し"
python3 tests/audit_export_k13a.py "$K" "$KD"

echo "== 35. K14a 承認待ち要約の書き出し"
python3 tests/pending_export_k14a.py "$K" "$KD"

echo "== 36. K16a 人間側の棚卸し表示（秘密名と操作仕様だけ。値は出さない）"
python3 tests/inventory_k16a.py "$K" "$SRV"

echo "== 37. K16b バックアップ検証のみ（復元せず形式・完全性・鍵一致だけ確かめる）"
python3 tests/backup_verify_k16b.py "$K" "$SRV"

echo "== 38. K17a 人間側 CLI のファイル入力（symlink 拒否・鍵ファイル 0600 の強制）"
python3 tests/input_hardening_k17a.py "$K"

echo "== 39. K18a 常駐サーバー起動時のファイル入力（鍵 0600・symlink・非通常ファイル・一覧できない親を通さない）"
python3 tests/server_input_k18a.py "$SRV" "$K"

echo "== 40. K19a 人間側 CLI の公開鍵入力（checkpoint verify・restore --pubkey の symlink 拒否・一覧できない親を通さない）"
python3 tests/pubkey_input_k19a.py "$K"

echo "== 41. K20a 状態像ファイルの権限 0600 の強制（人間側 CLI の全コマンド・常駐サーバー起動）"
python3 tests/state_mode_k20a.py "$SRV" "$K"

echo "== 42. K21a 確認点ファイル入力（checkpoint verify・issue の既存確認点照合・restore・rotate-signing-key の symlink 拒否・一覧できない親を通さない）"
python3 tests/checkpoint_input_k21a.py "$K"

echo "== 43. K22b 登録資格・承認資格ファイル入力の失敗理由の切り分け（symlink・一覧できない親・権限・長さ・種類。全経路・サーバー起動）"
python3 tests/credential_input_k22b.py "$SRV" "$K"

echo "== 44. K23b 旧鍵・新鍵・署名鍵ファイル入力の失敗理由の切り分け（symlink・一覧できない親（非 root のみ）・権限・長さ・種類・P-256 範囲外。全経路・優先順・検査順）"
python3 tests/key_input_k23b.py "$K"

echo "== 45. K24b 書き出し読み取り（pending-show・audit-show）の入力失敗理由の切り分け（一覧できない親（非 root のみ）→ input_dir_unreadable・親の 3 通り・symlink 等は bad_export_file のまま・優先順・前後の同一）"
python3 tests/export_input_k24b.py "$K"

echo "== 46. K25a 状態型の内部欄への直接参照を禁止する見張り検査（定義モジュール以外が欄名に触れない）"
# 状態・不変条件を持つ型（RequestQueue・ApprovalBook・AuditLog・Gate・KuraEntry・Vault・LocalServer）の内部欄は、
# 定義モジュールの公開メソッド経由でだけ使う（ADR 0001 決定 2）。kura/ の他ファイル・tests/・docs/demo/ の .sigil が
# 「.欄名」で直接触れていないことを文字列検査で確かめる。要約・結果などの受け渡し用の値（DTO）の欄は対象外。
# 限界: 文字列検査は見張りにとどまる。別名（let で受け直す等）・型の取り違えが起きる同名の欄（items・used 等は
# 複数の型にあるため、いずれかの型の定義モジュールなら許す）・メソッド呼び出し形式 ".名前(" は見ない（構造体リテラル・ドットと欄名の間の改行・use 行との同居は塞いである）。迂回では抜けうる。
# 言語側で欄の公開範囲を閉じられるようになったら、この検査はそちらの確認に置き換える。
python3 - <<'PYEOF3'
import glob, re, sys
# 欄名 → その欄名を持つ状態型の定義モジュール（self. 経由・定義モジュール内の利用は対象外）
OWNERS = {}
def own(path, fields):
    for f in fields.split():
        OWNERS.setdefault(f, set()).add(path)
own("kura/approval_request.sigil", "next_id items")
own("kura/approval.sigil", "items")
own("kura/audit.sigil", "entries max_entries")
own("kura/gate.sigil", "specs used log")
own("kura/entry.sigil", "vault gate book queue log held ttl reg_hash app_hash signing_pub_hash")
own("kura/vault.sigil", "kek items has_kek_check kek_check_nonce kek_check_sealed")
own("kura/server.sigil", "entry registration_hash approval_hash lock listener state_path")
# 同名の別の欄（受け渡し用の値 Approval.used など）を定義モジュール内で使うため
OWNERS["used"].add("kura/approval.sigil")
files = sorted(glob.glob("kura/*.sigil") + glob.glob("tests/*.sigil") + glob.glob("docs/demo/*.sigil"))
# 型名 → 定義モジュール（定義モジュール以外での構造体リテラル構築 型名 { 欄: ... } も直接参照とみなす）
TYPES = {
    "RequestQueue": "kura/approval_request.sigil", "ApprovalBook": "kura/approval.sigil",
    "AuditLog": "kura/audit.sigil", "Gate": "kura/gate.sigil", "KuraEntry": "kura/entry.sigil",
    "Vault": "kura/vault.sigil", "LocalServer": "kura/server.sigil",
}
def blank(m):  # 改行は残して行番号を保つ
    return "".join(c if c == "\n" else " " for c in m.group(0))
bad = []
for path in files:
    text = open(path, encoding="utf-8").read()
    text = re.sub(r'"(?:\\.|[^"\\\n])*"', '""', text)  # 文字列リテラルを空に
    text = re.sub(r'//[^\n]*', blank, text)  # コメントを空白に
    text = re.sub(r'(?m)(?:^|(?<=;))[ \t]*(?:use|module)[ \t]+[^;\n]*;?', blank, text)  # use / module 文（; まで）
    def line_of(pos):
        return text.count("\n", 0, pos) + 1
    # ドットと欄名の間の空白・改行を許す。メソッド呼び出し形式 .名前( は見ない
    for m in re.finditer(r'\.\s*([A-Za-z_][A-Za-z0-9_]*)\b(?!\s*\()', text):
        f = m.group(1)
        if f in OWNERS and path not in OWNERS[f]:
            bad.append("%s:%d: 状態型の内部欄 .%s への直接参照" % (path, line_of(m.start(1)), f))
    for t, owner in TYPES.items():
        if path == owner:
            continue
        for m in re.finditer(r'\b' + t + r'\s*\{\s*(?:[A-Za-z_][A-Za-z0-9_]*\s*:|\})', text):
            bad.append("%s:%d: 状態型 %s の構造体リテラルでの構築" % (path, line_of(m.start()), t))
if bad:
    sys.exit("\n".join(bad))
print("ok: %d ファイルに直接参照なし" % len(files))
PYEOF3

echo "== 47. K25c 書き出し読み取りの記述子側の種類確認の見張り（read_export_fd が byte_len() より前に mode() を呼ぶ。故障注入つき）"
# ADR 0020 決定 1・4。開いた記述子で、長さの確認より前に File.mode() で通常ファイルであることを明示的に確かめる。
# 限界: 文字列検査は見張りにとどまる（別名・間接呼び出し・コメントや文字列での偽装は、コメントと文字列リテラルを除くことで一部だけ塞ぐ）。
# 動作の保証は 42〜45 の実バイナリの試験と、次の 48 の競合の観察試験が担う。
python3 - <<'PYEOF4'
import re, sys
text = open("kura/cli.sigil", encoding="utf-8").read()

def guard(src):
    """read_export_fd の本体で mode() が byte_len() より前にあるかを返す（エラーなら None と理由）。"""
    m = re.search(r'\nfn read_export_fd\b[^\n]*\n(.*?)\n\}\n', src, re.S)
    if not m:
        return None, "read_export_fd が見つからない"
    body = m.group(1)
    body = re.sub(r'"(?:\\.|[^"\\\n])*"', '""', body)  # 文字列リテラルを空に
    body = re.sub(r'//[^\n]*', "", body)                   # コメントを除く
    first_len = None
    for x in re.finditer(r'\bfile\s*\.\s*byte_len\s*\(', body):
        first_len = x.start()
        break
    fm = [x.start() for x in re.finditer(r'\bfile\s*\.\s*mode\s*\(', body)]
    if not fm:
        return False, "read_export_fd が file.mode() を呼んでいない"
    if first_len is None:
        return False, "read_export_fd が file.byte_len() を呼んでいない（検査の前提が変わった）"
    if fm[0] > first_len:
        return False, "mode() が byte_len() より後にある"
    return True, "ok"

ok, why = guard(text)
if not ok:
    sys.exit("K25c 見張り: " + why)
# 故障注入 1: read_export_fd の mode() の呼び出し 1 行を外すと検査が落ちる
mline = re.search(r'\n[^\n]*let _ = file\.mode\(\)[^\n]*', text)
if not mline or text.count(mline.group(0)) != 1:
    sys.exit("K25c 見張り: 故障注入の対象（let _ = file.mode() の 1 行）が見つからない")
broken = text.replace(mline.group(0), "", 1)
bad, _ = guard(broken)
if bad:
    sys.exit("K25c 見張り: mode() を外しても検査が落ちない（検査が効いていない）")
# 故障注入 2: 順序を逆にする（mode() を最初の byte_len() の行の後ろへ）と検査が落ちる
swapped = text.replace(mline.group(0), "", 1)
# 挿入先は read_export_fd の本体の中の、最初の byte_len() の行に限る（ファイル全体で最初の行は別の関数にある）
fn_start = swapped.index("\nfn read_export_fd")
tail = swapped[fn_start:]
tail, n = re.subn(r'(\n[^\n]*let size = file\.byte_len\(\)[^\n]*)', lambda x: x.group(1) + mline.group(0), tail, count=1)
if n != 1:
    sys.exit("K25c 見張り: 故障注入 2 の挿入先（read_export_fd の let size = file.byte_len()）が見つからない")
swapped = swapped[:fn_start] + tail
# 注入が read_export_fd の中で mode() を byte_len() の後ろに置いたこと（mode() を外しただけではないこと）を確かめる
inj_body = re.search(r'\nfn read_export_fd\b[^\n]*\n(.*?)\n\}\n', swapped, re.S).group(1)
if not re.search(r'file\.byte_len\(\).*file\.mode\(\)', inj_body, re.S):
    sys.exit("K25c 見張り: 故障注入 2 が順序の逆転になっていない")
bad2, why2 = guard(swapped)
if why2 != "mode() が byte_len() より後にある":
    sys.exit("K25c 見張り: 順序の逆転が順序の理由で検出されていない: " + why2)
if bad2:
    sys.exit("K25c 見張り: mode() が byte_len() より後でも検査が落ちない（検査が効いていない）")
# 戻すと通る
ok2, _ = guard(text)
if not ok2:
    sys.exit("K25c 見張り: 元に戻しても検査が通らない")
print("ok: read_export_fd は byte_len() より前に mode() を呼ぶ（故障注入 2 通りで検査が落ちることを確認）")
PYEOF4

echo "== 48. K25c 書き出し読み取りの競合の観察試験（通常ファイルとディレクトリの rename 入れ替え中に pending-show・audit-show を各 100 回。FIFO は含めない）"
python3 tests/export_race_k25c.py "$K"
