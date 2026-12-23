---
paths:
  - "frontend/src/components/revisions/**"
  - "frontend/src/app/documents/*/compare/**"
  - "frontend/src/app/compare.css"
  - "frontend/src/lib/{api-revisions,compare-model,history-model,revision-actions-model}*"
---

# 판 흐름 · 기록 · 비교

경로는 `frontend/` 기준.

- `src/lib/api-revisions.ts` — 판 흐름(`freezeRevision` · `unfreezeRevision` · `publishRevision` · `openNextRevision`) · `compareSources`(`rev-<판 id>` · `snap-<기록 id>`) · `listEvents` · `readFreezeBlockers`(409 `checks_blocking`의 목록)와 `BlockDiff`.
- `compare-model.ts` — `groupUnchanged`(같은 블록 접기, 펴려면 `locateGroups`의 자리) · `pickWordsForSide` · `buildCompareHref`. 자동 저장 제어기의 `flush()`는 얼림 · PDF · 되돌리기 앞에서 친 글이 서버에 갈 때까지 기다린다(실패하면 까닭과 함께 멈춤).
- `src/components/revisions/`
  - `step-track`(작성에서 발행까지 다섯 단계 — 서버 `steps`를 그대로) · `next-step-card`(지금 할 일 하나 S18 — 아는 것(기한 · 열린 의견 · EQUIS의 상태와 날짜)은 칩으로. 무엇을 고를지는 `lib/next-step-model.ts` `findNextStep`, 단추는 부르는 쪽이 넣는다: 문서 화면은 `documents/document-progress`, 편집 화면은 확정된 판일 때 머리의 단추를 이리로 옮긴다) · `equis-recheck`(EQUIS를 바로 다시 묻고 판을 다시 읽는다 — 판정은 서버 `equis_match`) · `equis-open-link`(EQUIS 열기 S27 — 아는 문서면 그 문서로, 아니면 `me.equis_url` 첫 화면으로). EQUIS에서 바뀐 것은 이틀까지 늦게 온다 — 기다리는 단계와 발행 창에 `equis.delay`로 적는다
  - `revision-actions`(서버 `actions`만 그림 · 얼림 앞 `flush` → 떠난 편집기의 마지막 저장을 기다리고(`waitForLastSaves`) 두 언어의 의견을 새로 읽어, 안 닫힌 것이 있거나 못 읽었거나 저장하지 못해 남긴 글이 있으면(다른 언어의 것도, 문서 화면에서도) `freeze-threads-dialog`(`freeze-open-threads-dialog | count | item-<id> | view | cancel | confirm | unknown` · `freeze-kept-text` 어느 언어인지, 막지 않는다 D38) → 원문을 잠그고(`onFreezing` — 편집기의 `isFreezing`) 한 번 더 `flush` → 얼림. 얼린 뒤에는 편집기가 새로 뜰 때까지 풀지 않는다 · 누른 때부터 답까지 `onBusy`(편집기가 언어를 옮기지 않게), 거꾸로 옮기는 중이면 `isBlocked` · 답을 받지 못했거나(`isAnswerLost`) 판이 다른 상태라고 거절됐으면(`lib/revision-actions-model.ts` `isStateRefusal`) 넷 다 `onChanged`로 판을 다시 읽는다 — 서버는 이미 했을 수 있다(잠금은 풀고, 그 사이 친 글은 남긴 글로 온다) · `revision-action-<action>` · `lib/revision-actions-model.ts` `pickPrimaryAction`으로 다음 걸음 하나만 단추, 나머지와 `menuItems`는 `revision-more` 메뉴. 먼저 할 일이 따로 있으면 `primaryVariant="secondary"`) · `freeze-blocked-dialog` · `unfreeze-dialog` · `publish-dialog`(EQUIS가 이 판을 알면 그 날짜로 채운다 `publish-equis`) · `published-banner`
  - `next-revision-dialog`(`next-revision-rev | confirm | cancel | error` — 새 Rev.를 먼저 정한다. 제안 `next_rev`와 같은 번호의 거절 `next_rev_same`은 서버) · `revision-dates`(승인일 · 시행일 — 발행 띠 · 판 목록 · 기록이 함께 쓴다)
  - **앞 판과의 비교**는 `compare-model.ts` `buildPreviousCompareHref`(서버 `previous`, 두 판에 다 있는 언어로만) 한 길 — 편집 화면 `⋯`의 `compare-previous-menu` · 판 목록 `revision-compare-<id>` · 기록 `history-compare-previous`.
  - `activity-list`(판의 사건 — 문서 화면의 `activity-card`와 편집 화면의 이력이 함께 쓴다. payload는 `lib/history-model.ts` `describeEvent`가 말로(차수 번호 · 언어 · 열린 채 남은 의견 수), 그림과 색은 `pickEventLook`, 제안을 받은 사건은 그 의견으로 가는 `history-event-comment-<i>`)
  - `history-panel`(저장 기록 + `activity-list` — 줄에 올리면 지금과 비교 · `history-restore-<id>`, 되돌린 뒤 `onRestored` — 편집기가 다시 읽힐 때까지 읽기 전용으로).
  - 비교 화면은 `app/documents/[id]/compare/page.tsx`(`compare-*` testid, 더함 색은 포인트 색이 아니라 `status-published-ink` — 사람마다 바뀌는 색이 지움 · 바뀜과 겹치지 않게). 문서 안 링크는 같은 쪽(`data-side`)의 그 블록으로만 가고, 접혀 있거나 그쪽에 없으면 아무 일도 없다.
- `compare.css`(판 비교의 흐름도 표시 — 서버가 단 `md-flow-added · removed · changed`를 선 굵기 · 점선 · 색으로, 비교 화면에서만 얹는 표시라 `preview.css`에 두지 않는다 · 화살촉은 `fill`로)
