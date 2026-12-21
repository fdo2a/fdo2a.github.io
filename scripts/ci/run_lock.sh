#!/usr/bin/env bash
# 루틴 선점 잠금 — 같은 세션의 US 루틴이 여러 개 떠도 작성은 하나만 한다.
#
#   KEY=$(bash scripts/ci/run_lock.sh key us)        # us-<세션 날짜>
#   bash scripts/ci/run_lock.sh key us --session D    # us-D — 늦은 글처럼 세션을 이미 정한 런(2026-11-27)
#   bash scripts/ci/run_lock.sh acquire "$KEY" [stale_minutes=180]
#     exit 0  잡았다 → 진행   exit 3  다른 런이 잡고 있다 → 끝낸다
#     exit 4  원격 확인 실패·push 거부 → 진행 안 함
#   bash scripts/ci/run_lock.sh renew "$KEY"          # 살아 있다는 표시(오래 걸리는 단계 앞에서)
#     exit 0  갱신   exit 3  더는 우리 잠금이 아니거나 갱신이 거부·실패했다 → 쓰지 말고 끝낸다
#   bash scripts/ci/run_lock.sh renew "$KEY" judging|fixing   # 판정·수정 단계에 들어섰다(뒤의 renew 도 이 표시를 이어 단다)
#   bash scripts/ci/run_lock.sh renew "$KEY" clear    # 표시를 뗀다 — 브리프 발행 push 가 끝난 직후(뉴스 이어 쓰기가 막히지 않게)
#   bash scripts/ci/run_lock.sh hold "$KEY" <사유 부호>  # 세운다 — 사람이 unhold 하기 전에는 어떤 런도 잡지 못한다
#     exit 0·4·5 는 release 와 같다
#   bash scripts/ci/run_lock.sh unhold "$KEY"         # 사람 또는 resume-on-fix — 세움·죽은 판정 표시를 released 로. 살아 있는 맨 잠금이면 exit 3
#   bash scripts/ci/run_lock.sh release "$KEY"        # 자기가 잡은 잠금만 푼다 — 판정 표시가 달린 클론이면 풀지 않고 세운다
#   bash scripts/ci/run_lock.sh acquire "$KEY" 120 brief-out   # 브리프가 원격 main 에 있을 때만 — 죽은 판정 표시를 넘겨받는다(세움은 아니다)
#     exit 0  풀었다·이미 남의 것·이미 없다   exit 4  확인 실패(원격·로컬)   exit 5  push 거부 — 잠금이 남았다
#     (4·5 는 재시도 루틴을 stale 까지 막는다 — 조용히 끝내지 말고 보고한다)
#
# 원리: `refs/heads/locks/<name>` 을 부모 없는 빈 커밋으로 만든다. 같은 이름의 ref 는 한 번만
# 생긴다. 잡은 커밋 SHA 를 .git/run_lock_<name> 에 적어 두고, renew·release 는 그 SHA 에 대한
# --force-with-lease 로만 움직인다 — 남이 넘겨받은 잠금을 지우거나 덮지 못한다(codex #2).
# stale_minutes 는 **마지막 갱신** 이후 시간이다(codex #1).
#
# **release 는 ref 를 지우지 않는다.** 제목이 `released ` 로 시작하는 빈 커밋으로 바꾼다 — 클라우드
# 루틴의 git 경로는 ref 삭제 push 를 거부하고(2026-10-19 US 런, 9/26 이후 삭제는 로컬 1건뿐)
# 갱신 push 는 통과시킨다. acquire 와 routine_due.py 는 released 표시를 「잠금 없음」으로 본다.
# 설계: docs/superpowers/specs/2026-10-20-run-lock-release-marker.md
#
# **판정 중 표시와 세움(2026-11-22).** 발행 전 검사에서 받아들인 정확성 수정이 생길 수 있는 단계(판정·수정)에
# 들어서면 잠금 제목 끝에 ` state=judging|fixing` 을 단다. 그 표시가 남은 잠금은 stale 이어도 넘겨받지 않는다
# (exit 6) — 세션이 고치다 죽었으니 처음부터 다시 쓰면 그 수정이 사라진다. `hold` 는 제목 `held <name> … reason=<부호>`
# 로 바꾸고 그 뒤 acquire 는 언제나 exit 6. 둘 다 `unhold`(사람, 또는 고친 코드가 main 에 올라온 뒤
# resume-on-fix — scripts/ci/resume_on_fix.py, 세션당 3번까지)로만 풀린다. routine_due.py 는 둘을 HOLD 로 읽는다.
# 설계: ../plans/attachments/2026-11-17-prepub-all/us_interim_hold_design_v1.md §10.2 (로컬)
#
# 키(codex #3): 뉴욕 시각에서 17시간을 뺀 날짜 = 그 시각까지 끝났을 수 있는 가장 최근 세션.
# KST 자정을 넘겨도 같은 세션은 같은 이름이다.
#
# 왜: 2026-09-26 US 루틴이 푸시 웹훅으로 새벽에 10번 떴고 넷이 동시에 작성하다 5시간 한도를
# 함께 태웠다. 설계: docs/superpowers/specs/2026-09-26-routine-lock-and-news-freeze.md
set -u
cmd=${1:?key|acquire|renew|hold|unhold|release}
remote=${RUN_LOCK_REMOTE:-origin}

if [ "$cmd" = key ]; then
  # 규칙은 routine_due.py 한 곳에 있다 — 재시도 루틴이 확인하는 이름과 어긋나면 살아 있는
  # 런을 못 보고 겹쳐 뜬다. us = 뉴욕 −16h45m(2026-11-23), kr = 서울 −16h, jp_daily = 도쿄 −15h30m.
  prefix=${2:?prefix}
  shift 2
  exec python3 "$(dirname "$0")/routine_due.py" lock-name "$prefix" "$@"
fi

name=${2:?lock name}
stale=${3:-180}
after_brief=${4:-}               # acquire 의 넷째 인자 `brief-out` = 부른 쪽이 원격 main 에 브리프가 있음을 확인했다
ref="refs/heads/locks/${name}"
gitdir=$(git rev-parse --git-dir) || exit 4
own="${gitdir}/run_lock_${name}"
seen="refs/run_lock/${name}"     # 원격 끝을 받아 두는 로컬 ref — FETCH_HEAD 는 다른 fetch 와 섞인다
push_err= read_err=              # set -u: 실패 경로가 읽기 전에 늘 정의돼 있어야 한다

after_release() {
  # A confirmed release remains successful even if the retry service is unavailable.
  if [ "$word" = released ] && [ "$remote" = origin ]; then
    if [ "${REPORT_RETRY_WORKER:-}" = 1 ]; then
      printf '%s\n' "$sha" > "$own.released"
      return
    fi
    python3 "$(dirname "$0")/retry_release.py" "$name" "$sha" ||
      echo "run_lock: immediate retry unavailable for ${name}; scheduled retries remain" >&2
  fi
}

new_commit() {
  # $1 = lock | released. nonce: 서로 다른 컨테이너가 같은 초·같은 pid 로 같은 SHA 를 만들면
  # 둘 다 push 에 성공한 것으로 보인다(codex 설계 검토 #4).
  # $2 = 제목 꼬리(선택): ` state=judging` · ` reason=recovery_needed`
  local tree nonce
  tree=$(git mktree </dev/null) || return 1
  nonce=$(od -An -N8 -tx1 /dev/urandom 2>/dev/null | tr -d ' \n')
  [ -n "$nonce" ] || nonce="${RANDOM}${RANDOM}${RANDOM}"
  git -c user.name=routine-lock -c user.email=routine-lock@users.noreply.github.com \
    commit-tree "$tree" -m "$1 ${name} $(date -u +%FT%TZ) pid $$ ${nonce}${2:-}"
}

read_tip() {
  # 원격 잠금의 지금 끝 → tip(없으면 빈 값)·tip_subject·tip_time. 확인 못 하면 1.
  # lease 는 제목을 읽은 바로 그 커밋으로 건다(ls-remote 와 fetch 사이에 움직였을 수 있다).
  # 같은 클론의 다른 호출이 $seen 을 덮을 수 있으니 SHA 를 먼저 고정하고 그 커밋에서만 읽는다.
  local out
  tip= tip_subject= tip_time= read_err=
  repair_tip=
  local repair_ref="refs/heads/immediate/${name}/repair"
  out=$(git ls-remote "$remote" "$ref" "$repair_ref" 2>&1) || { read_err=$out; return 1; }
  repair_tip=$(printf '%s\n' "$out" | awk -v r="$repair_ref" '$2 == r {print $1}')
  [ -n "$(printf '%s\n' "$out" | awk -v r="$ref" '$2 == r')" ] || return 0
  out=$(git fetch -q "$remote" "+${ref}:${seen}" 2>&1) || { read_err=$out; return 1; }
  out=$(git rev-parse --verify -q "${seen}^{commit}" 2>&1) || { read_err="cannot resolve ${seen}"; tip=; return 1; }
  tip=$out
  out=$(git log -1 --format='%ct %s' "$tip" 2>&1) || { read_err=$out; tip=; return 1; }
  tip_time=${out%% *}
  tip_subject=${out#* }
}

read_own() {
  # 소유 파일의 SHA. 못 읽거나 SHA 가 아니면 1 — 빈 lease 로 push 하면 실패를 「taken over」로 읽게 된다.
  mine=$(cat "$own" 2>/dev/null) || return 1
  case "$mine" in
  *[!0-9a-f]* | '') return 1 ;;
  esac
  [ ${#mine} -eq 40 ] || [ ${#mine} -eq 64 ]
}

own_state() {
  # 우리가 쥔 잠금 커밋($mine)의 제목에 달린 판정 표시 → own_mark(없으면 빈 값). 못 읽으면 1.
  # **표시는 따로 적어 두지 않고 lease 를 거는 바로 그 커밋에서 읽는다**(codex 구현 2·3회차 #1). 표시를 로컬
  # 파일에 따로 두면 같은 클론의 두 renew 가 겹칠 때 파일과 원격이 어긋나는 순서가 생긴다. push 는 원격 끝이
  # $mine 일 때만 통과하므로, 통과한 새 커밋의 표시는 언제나 그 직전 원격 커밋의 표시에서 나온 것이다.
  local subj
  subj=$(git log -1 --format=%s "$mine" 2>/dev/null) || return 1
  case "$subj" in
  lock\ *\ state=judging) own_mark=judging ;;
  lock\ *\ state=fixing) own_mark=fixing ;;
  lock\ *) own_mark= ;;
  *) return 1 ;;
  esac
}

say_err() { [ -n "${1:-}" ] && printf '%s\n' "$1" | sed 's/^/  git: /' >&2; return 0; }

case "$cmd" in
acquire)
  sha=$(new_commit lock) || { echo "run_lock: cannot build a lock commit — not proceeding" >&2; exit 4; }
  # 원격이 움직이면(누가 먼저 넘겨받았다·풀었다) 다시 본다. 세 번이면 경합 중이니 물러난다.
  for attempt in 1 2 3; do
    if push_err=$(git push -q "$remote" "${sha}:${ref}" 2>&1); then
      rm -f "$own.repair"
      echo "$sha" >"$own"
      echo "run_lock: acquired ${name}"
      exit 0
    fi
    if ! read_tip; then
      echo "run_lock: cannot read ${name} on ${remote} — not proceeding" >&2
      say_err "$push_err"; say_err "$read_err"
      exit 4
    fi
    if [ -z "$tip" ]; then
      [ "$attempt" -lt 3 ] && continue
      echo "run_lock: push failed and no lock exists — cannot tell, not proceeding" >&2
      say_err "$push_err"
      exit 4
    fi
    case "$tip_subject" in
    held\ *)
      echo "run_lock: ${name} is held (prepub hold) — a person must unhold it; not proceeding"
      exit 6
      ;;
    released\ *) why="previous run released it" ;;
    *\ state=judging | *\ state=fixing)
      age=$(( ($(date +%s) - tip_time) / 60 ))
      if [ "$age" -lt "$stale" ]; then
        echo "run_lock: ${name} held by another run (last sign of life ${age} min ago) — stop"
        exit 3
      fi
      if [ "$after_brief" != brief-out ]; then
        echo "run_lock: ${name} died while judging or fixing review findings (${age} min silent) — a person must unhold it; not proceeding"
        exit 6
      fi
      # 브리프는 이미 나갔다 — 표시는 브리프 push 와 clear 사이에 죽은 흔적이다. 뉴스 이어 쓰기는 넘겨받는다.
      why="holder silent for ${age} min after the brief was published"
      ;;
    *)
      age=$(( ($(date +%s) - tip_time) / 60 ))
      if [ "$age" -lt "$stale" ]; then
        echo "run_lock: ${name} held by another run (last sign of life ${age} min ago) — stop"
        exit 3
      fi
      why="holder silent for ${age} min"
      ;;
    esac
    if push_err=$(git push -q --force-with-lease="${ref}:${tip}" "$remote" "${sha}:${ref}" 2>&1); then
      rm -f "$own.repair"
      echo "$sha" >"$own"
      case "$why" in
      previous*)
        echo "run_lock: acquired ${name} (${why})"
        if [ "$remote" = origin ] && [ "$tip" = "$repair_tip" ]; then
          python3 "$(dirname "$0")/retry_release.py" --acquired "$name" "$tip" "$sha" ||
            echo "run_lock: repair check unavailable for ${name}" >&2
        fi
        ;;
      *) echo "run_lock: took over ${name} (${why})" ;;
      esac
      exit 0
    fi
    expected=$tip
    if ! read_tip; then
      echo "run_lock: cannot read ${name} after a refused push — not proceeding" >&2
      say_err "$push_err"; say_err "$read_err"
      exit 4
    fi
    if [ "$tip" = "$expected" ]; then
      # 아무도 움직이지 않았는데 거부됐다 — 경합이 아니라 push 경로의 거부다(codex 설계 검토 #2).
      echo "run_lock: push refused for ${name} (remote unchanged) — not proceeding" >&2
      say_err "$push_err"
      exit 4
    fi
  done
  echo "run_lock: ${name} kept moving under another run — stop"
  exit 3
  ;;
renew)
  case "${3:-}" in
  '' | judging | fixing | clear) ;;
  *) echo "usage: run_lock.sh renew <name> [judging|fixing|clear]" >&2; exit 2 ;;
  esac
  [ -f "$own" ] || { echo "run_lock: this clone does not hold ${name}" >&2; exit 3; }
  read_own || { echo "run_lock: cannot read ${own} — stop writing" >&2; exit 3; }
  own_state || { echo "run_lock: cannot read our lock commit for ${name} — stop writing" >&2; exit 3; }
  mark=${3:-$own_mark}
  case "$mark" in judging | fixing) tail=" state=${mark}" ;; *) tail= ;; esac   # clear = 표시를 뗀다
  sha=$(new_commit lock "$tail") || { echo "run_lock: cannot build a renew commit for ${name} — stop writing" >&2; exit 3; }
  if push_err=$(git push -q --force-with-lease="${ref}:${mine}" "$remote" "${sha}:${ref}" 2>&1); then
    echo "$sha" >"$own"
    echo "run_lock: renewed ${name}${tail}"
    exit 0
  fi
  # 어느 쪽이든 쓰지 않는다(exit 3). 메시지만 갈라 둔다.
  if read_tip && [ "$tip" = "$mine" ]; then
    echo "run_lock: renew of ${name} was refused (still ours, not renewed) — stop writing" >&2
    say_err "$push_err"
  else
    echo "run_lock: ${name} is no longer ours — stop writing" >&2
  fi
  exit 3
  ;;
hold | release)
  if [ "$cmd" = hold ]; then
    # 사유는 우리가 정한 부호만 — 공개 ref 제목에 자유 글을 싣지 않는다
    case "${3:-}" in
    recovery_needed | style_abort | facts_unmarked) ;;
    *) echo "usage: run_lock.sh hold <name> recovery_needed|style_abort|facts_unmarked" >&2; exit 2 ;;
    esac
    word=held tail=" reason=$3" done_msg="held ${name} (${3})"
  else
    word=released tail= done_msg="released ${name}"
  fi
  [ -f "$own" ] || { echo "run_lock: this clone does not hold ${name} — nothing ${word}"; [ "$cmd" = hold ] && exit 4; exit 0; }
  read_own || { echo "run_lock: cannot read ${own} — NOT ${word}" >&2; exit 4; }
  if [ "$cmd" = release ]; then
    own_state || { echo "run_lock: cannot read our lock commit for ${name} — NOT released" >&2; exit 4; }
    case "$own_mark" in
    judging | fixing)
      # 판정·수정을 시작한 런이 쓰지 않고 끝난다 — 풀면 재시도가 처음부터 다시 써 받아들인 수정이 사라진다.
      # 지시문이 release 를 부르는 자리(중단 경로)가 어디든 여기서 세움으로 바꾼다(codex 구현 1회차 #3).
      word=held tail=" reason=recovery_needed" done_msg="held ${name} (was marked ${own_mark} — a person must unhold it)"
      ;;
    esac
  fi
  sha=$(new_commit "$word" "$tail") || { echo "run_lock: cannot build a ${word} commit for ${name} — NOT ${word}" >&2; exit 4; }
  if push_err=$(git push -q --force-with-lease="${ref}:${mine}" "$remote" "${sha}:${ref}" 2>&1); then
    rm -f "$own" "$own.repair"
    echo "run_lock: ${done_msg}"
    after_release
    exit 0
  fi
  if ! read_tip; then
    echo "run_lock: release push for ${name} failed and the remote cannot be read — NOT released" >&2
    say_err "$push_err"; say_err "$read_err"
    exit 4
  fi
  if [ "$tip" = "$sha" ]; then
    # push 는 적용됐는데 클라이언트가 실패로 받았다.
    rm -f "$own" "$own.repair"
    echo "run_lock: ${done_msg}"
    after_release
  elif [ -z "$tip" ]; then
    rm -f "$own" "$own.repair"
    echo "run_lock: ${name} is already gone — nothing to release"
    [ "$cmd" = hold ] && exit 4
  elif [ "$tip" = "$mine" ]; then
    echo "run_lock: ${word} push for ${name} was refused (remote still holds our lock) — NOT ${word}" >&2
    say_err "$push_err"
    exit 5
  else
    rm -f "$own" "$own.repair"
    echo "run_lock: ${name} was taken over by another run — left it alone"
    [ "$cmd" = hold ] && exit 4
  fi
  exit 0
  ;;
unhold)
  # 사람이 부른다(재료를 받아 복구했거나, 받아들인 수정을 버리기로 정했다). 또는 resume-on-fix 가 고친 코드 push 뒤에
  # 부른다(retry-gate.yml 의 resume 잡 — 다른 자동 경로는 부르지 않는다). 세움·판정 표시만 푼다.
  if ! read_tip; then
    echo "run_lock: cannot read ${name} — nothing changed" >&2; say_err "$read_err"; exit 4
  fi
  case "$tip_subject" in
  held\ * | *\ state=judging | *\ state=fixing) ;;
  *) echo "run_lock: ${name} is not held or marked — left it alone"; exit 3 ;;
  esac
  sha=$(new_commit released " unhold") || { echo "run_lock: cannot build a release commit — nothing changed" >&2; exit 4; }
  if push_err=$(git push -q --force-with-lease="${ref}:${tip}" "$remote" "${sha}:${ref}" 2>&1); then
    echo "run_lock: unheld ${name}"
    exit 0
  fi
  echo "run_lock: unhold push for ${name} was refused — nothing changed" >&2; say_err "$push_err"
  exit 5
  ;;
*)
  echo "usage: run_lock.sh key <prefix> | acquire <name> [stale_minutes] | renew <name> [judging|fixing] | hold <name> <code> | unhold|release <name>" >&2
  exit 2
  ;;
esac
