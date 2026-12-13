#!/usr/bin/env bash
# Kura K1・K2・K3a・K3b-1・K3b-2・K4a・K4b・K4c・K5a・K5b・K6a・K6b の試験。使い方: SIGIL=/path/to/sigil tests/run.sh（リポジトリの根で実行）
set -euo pipefail
SIGIL="${SIGIL:-sigil}"
cd "$(dirname "$0")/.."

echo "== 1. 検査（型・意図・効果）"
"$SIGIL" check --root . kura/storage.sigil
"$SIGIL" check --root . kura/http.sigil
"$SIGIL" check --root . kura/vault.sigil
"$SIGIL" check --root . tests/vault_k1.sigil
"$SIGIL" check --root . kura/audit.sigil
"$SIGIL" check --root . tests/audit_k2.sigil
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

echo "== 2. 公開 API に「値を読み出す入口」が無い（ADR 0001 決定 2）"
spec="$("$SIGIL" spec --root . kura/vault.sigil)"
methods="$(printf '%s\n' "$spec" | sed -n 's/^メソッド \(Vault\.[a-z_]*\)（公開）.*/\1/p' | sort | tr '\n' ' ')"
want="Vault.censor Vault.contains Vault.count Vault.from_bytes Vault.hmac Vault.http_call Vault.load_file Vault.new Vault.put Vault.save_file Vault.to_bytes "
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
awant="AuditLog.append AuditLog.append_digest AuditLog.can_append AuditLog.first_broken AuditLog.from_bytes AuditLog.head AuditLog.is_intact AuditLog.len AuditLog.load_file AuditLog.matches_head AuditLog.new AuditLog.new_bounded AuditLog.op_at AuditLog.save_file AuditLog.to_bytes "
if [ "$amethods" != "$awant" ]; then
  echo "監査ログの公開メソッドの集合が想定と違う: [$amethods] (想定 [$awant])" >&2
  echo "追記・削除・書き換えの入口を足すときは、追記のみ・連鎖の規則を壊さないことを確認して想定を更新すること" >&2
  exit 1
fi
echo "ok: 監査ログの公開メソッド = $amethods"

echo "== 5. K2 実行試験（0 = 全部通る。0 以外は失敗した検査の番号）"
"$SIGIL" --root . tests/audit_k2.sigil
echo "K2 も全て通った"

echo "== 6. K3a・K3b-2 操作ゲート: 公開 API の面（ADR 0001 決定 2・決定 3）"
gspec="$("$SIGIL" spec --root . kura/gate.sigil)"
gmethods="$(printf '%s\n' "$gspec" | sed -n 's/^メソッド \(Gate\.[a-z_]*\)（公開）.*/\1/p' | sort | tr '\n' ' ')"
gwant="Gate.add_op Gate.audit_bytes Gate.audit_len Gate.audit_op_at Gate.call_http Gate.call_http_approved Gate.calls Gate.from_bytes Gate.new Gate.run Gate.run_approved Gate.spec_of Gate.to_bytes "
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
ewant="KuraEntry.audit_summary KuraEntry.call KuraEntry.create KuraEntry.decide KuraEntry.from_bytes KuraEntry.load_file KuraEntry.put_secret KuraEntry.register_op KuraEntry.request_status KuraEntry.requests KuraEntry.save_file KuraEntry.to_bytes "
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
# コマンド名の分岐は固定の 8 つだけ。値を読み出す名前（get/read/show/export/dump/cat）の分岐が無い
cmds="$(sed -n 's/^  if cmd == "\([a-z]*\)" {$/\1/p' kura/cli.sigil | sort | tr '\n' ' ')"
ccmds="audit call decide init put register requests status "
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
head -c 32 /dev/urandom > "$KURA_TMP_E/kek"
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
