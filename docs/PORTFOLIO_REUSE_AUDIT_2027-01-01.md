# Portfolio-wide open-source reuse audit

**Reviewed:** 2027-01-01  
**Audit scope:** pod2m4b, IPTV-Discovery, Midwest HR Job Hunter, The Comedy Lab, Fli.cx TV, and the shared AI Collaboration OS.  
**Purpose:** identify small, verifiable improvements to port into existing branches. This is not a recommendation to adopt whole applications or add cross-project runtime dependencies.

## Executive decisions

| Project | Primary candidate | Secondary candidate | Decision |
|---|---|---|---|
| pod2m4b | [Audiobookshelf](https://github.com/audiobookshelf/audiobookshelf) | [m4b-tool](https://github.com/sandreas/m4b-tool) | Reuse podcast lifecycle and chapter edge-case behavior as references; retain our FFmpeg/Termux pipeline. |
| IPTV-Discovery | [IPTVnator](https://github.com/4gray/iptvnator) | [OpenIPTV](https://github.com/chikosan/openiptv) | Reuse IPTVnator's behavioral tests and edge cases; use OpenIPTV for web-style information architecture, not its parser. |
| Midwest HR Job Hunter | [ATS Scrapers](https://github.com/kalil0321/ats-scrapers) | [FreeHire](https://github.com/strelov1/freehire) | Port targeted fixtures/provider edge cases and source-harvesting ideas into the existing adapter contract. |
| The Comedy Lab | [ComedyCompanion](https://github.com/dereksweet/ComedyCompanion) | [Comedy Writers Room](https://github.com/talsraviv/comedy-writers-room) | Reuse set-list data concepts and independently implement a writer/audience feedback loop; neither is a drop-in code dependency. |
| Fli.cx TV | [Streamyfin](https://github.com/streamyfin/streamyfin) | [TIVIFY](https://github.com/AntonioVVilla/tivify) | Borrow TV/player interaction patterns; preserve the existing WebView-first Kotlin app and add native playback only where needed. |
| AI Collaboration OS | [Paca](https://github.com/Paca-AI/paca) | [Activepieces](https://github.com/Activepieces/activepieces) | Adapt permission, evidence, workflow, and agent-skill patterns as documentation/scripts; do not deploy either platform. |

**No whole-project adoption is approved by this audit.** No runtime dependencies are to be added solely because a candidate uses them. All reuse must be pinned to an inspected upstream revision and tested in the receiving project.

## Audit method and confidence

For each candidate, the review checked repository metadata, exact current default-branch paths, license metadata and license files where available, latest commit date/SHA, open-issue count, dependency manifests, test locations, and recent GitHub Actions results. The receiving project's existing implementation and tests were inspected before proposing a port.

GitHub's Dependabot-alert API was not available through the connected read interface. Therefore **no candidate is represented as having zero dependency/security alerts**. Where accessible, CodeQL, Trivy, OSV, and CI results are reported separately. A successful CI run is not a substitute for a dependency or security audit.

Upstream commit pins below are the revisions inspected. Recheck the license and dependency manifests at the exact revision immediately before copying code or fixtures.

## Ranked reuse backlog

### P0 — Midwest HR Job Hunter

#### 1. ATS Scrapers — MIT

- Repository: https://github.com/kalil0321/ats-scrapers
- Inspected revision: `637e0410ede7e8076fde258cb64b064c832999f3` (2027-01-01).
- Maintenance: 268 stars, 43 open issues; actively committed on the audit date.
- Relevant implementation:
  - `src/ats_scrapers/scrapers/greenhouse.py`
  - `src/ats_scrapers/scrapers/ashby.py`
  - `src/ats_scrapers/scrapers/lever.py`
  - `src/ats_scrapers/scrapers/workday.py`
  - `src/ats_scrapers/catalogue.py`
  - `ats-companies/{greenhouse,ashby,lever,workday,pinpoint,icims}.csv`
- Relevant tests/fixtures:
  - `tests/test_greenhouse.py`, `tests/test_greenhouse_details.py`
  - `tests/test_ashby.py`, `tests/test_ashby_details.py`
  - `tests/test_lever.py`, `tests/test_lever_details.py`
  - `tests/test_workday_engine.py`, `tests/test_workday_guards.py`, `tests/test_workday_routes.py`
  - `tests/fixtures/greenhouse_details/throttled_429.txt`
  - `tests/fixtures/workday_details/security_check_429.html`
- Test status: latest three visible CI runs completed successfully on 2027-01-01. The repository has provider-specific fixture tests, including throttling and closed/unavailable postings.
- Dependency/maintenance risk: Python package uses httpx, pandas, NumPy and optional columnar-data support; its public dataset client is not suitable as a runtime dependency for this Flask/SQLite app. The full published snapshot is explicitly multi-gigabyte. 43 open issues require triage; no claim of zero security alerts.
- Port:
  1. Compare our current Greenhouse, Lever, Ashby and Workday adapters against the upstream edge-case fixtures.
  2. Add only missing locally authored or license-attributed fixtures for 429/Retry-After, 503, removed postings, malformed payloads, pagination, and provider-specific location fields.
  3. Use the company CSVs only as employer/board research leads; verify every official employer URL and board identifier independently before activation.
  4. Keep our existing canonical listing model, source evidence, qualification rules, and per-board activation gate.

#### 2. FreeHire — MIT

- Repository: https://github.com/strelov1/freehire
- Inspected revision: `025ea41d78326f865e49052371594d53d7020fb8` (2027-01-01).
- Maintenance: 4,337 stars, 20 open issues; active on the audit date.
- Relevant implementation:
  - `internal/ingest/linksource/greenhouse.go`
  - `internal/ingest/linksource/ashby.go`
  - `internal/ingest/linksource/workday_path_test.go`
  - `internal/ingest/linksource/registry_test.go`
  - `cmd/harvest-ats/{candidates.go,extract.go,resolve.go}`
  - `cmd/harvest-ats/{candidates_test.go,extract_test.go,resolve_test.go}`
  - `cmd/close-chronic-boards/{empty_feed.go,empty_feed_test.go,metrics.go,metrics_test.go}`
- Test status: extensive Go unit/integration/fuzz tests. Latest visible `govulncheck` passed; latest `osv` workflow failed on 2027-01-01. This is a security-check failure to investigate, not proof of a vulnerability in a module we would port.
- Dependency/maintenance risk: large Go 1.27 full-stack application with PostgreSQL, Redis, S3, Meilisearch, browser automation, and many dependencies. Its tech-job focus and backend architecture do not fit our local Flask/SQLite app.
- Port: small source-harvesting state transitions, stable source identity, closed/empty-board detection tests, and per-source provenance ideas only. Do not import its database, cloud infrastructure, auto-apply system, or scraping stack.

**Existing overlap:** our app already has Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Phenom, and Workday adapters; `job_boards.json`; retry/response-size handling; `tools/test_fetch_resilience.py`; Greenhouse salary/publication-date fixtures; and a Michigan Workday catalog audit. This is not a greenfield connector project.

### P0 — IPTV-Discovery

#### 1. IPTVnator — MIT

- Repository: https://github.com/4gray/iptvnator
- Inspected revision: `615d3bd009a17e3b37134ffec5c6489527a2fe0b` (2027-01-01).
- Maintenance: 8,284 stars, 133 open issues; actively maintained, with a dependency-refresh commit on the audit date.
- Relevant implementation:
  - `apps/web/src/app/services/playlist-file-import.ts`
  - `apps/web/src/app/iptv-playlist-parser.contract.spec.ts`
  - `libs/epg/data-access/src/lib/epg.service.ts` and `epg.service.spec.ts`
  - `apps/electron-backend/src/app/workers/epg-parser.worker.spec.ts`
  - `libs/playlist/m3u/feature-player/src/lib/epg-guide/`
  - `apps/web/src/app/services/player.service.spec.ts`
  - `apps/web/src/app/couch-mode/` (remote/TV navigation behavior)
- Test status: broad parser, EPG, catch-up, playlist, playback, Android checkpoint, and TV interaction tests exist. Latest visible CI/build workflows were queued or pending at audit time; do not infer a green current build from repository activity alone.
- Dependency/maintenance risk: large Nx monorepo spanning Electron, web, PWA, TV clients, backend, and mobile shell. 133 open issues. Porting the application or its full dependency graph would be disproportionate.
- Port: selected parser contract fixtures, XMLTV/EPG edge cases, catch-up timeline tests, focus/remote navigation cases, and playlist refresh behavior. Translate these into our Python/Kotlin boundaries rather than importing the Nx application.

#### 2. OpenIPTV — MIT

- Repository: https://github.com/chikosan/openiptv
- Inspected revision: `1ae1be1bd6982e80bc8885254bcf5a2403972e09` (2026-07-11).
- Maintenance: 4 stars, 1 open issue; small project, no recent commit since July 2026.
- Relevant implementation:
  - `app/page.tsx` and `components/` (web-style home and playlist UX)
  - `components/epg/epg-grid.tsx`, `components/epg/program-info.tsx`
  - `components/player/video-player.tsx`
  - `lib/store/playlist-store.ts`
  - `lib/epg/xmltv-parser.ts`, `lib/epg/epg-manager.ts`
  - `lib/m3u8-parser.ts`
- Test status: CI lint/build passed in the latest visible run (2026-12-09), but that workflow runs on a self-hosted runner. The Android tests are Capacitor template smoke tests; no meaningful M3U/EPG parser test suite was found.
- Dependency/maintenance risk: Next.js/React/Capacitor plus HLS/video.js and several UI/state dependencies. Tiny maintainer/user base. Parser review found a no-op hash coercion (`hash = hash & hash`) in channel ID generation; do not port that parser or treat it as a correctness reference.
- Port: web-style home screen information architecture, local playlist/watch-history UX, and EPG presentation concepts only. Rebuild those ideas in the existing Compose app and keep the Android app's local-first model.

**Other accepted IPTV references (supporting, not top-two):**
- [TIVIFY](https://github.com/AntonioVVilla/tivify), MIT, revision `757c555b5a2804b491739f306c34017dac5f3e4a`: `android/app/src/main/java/com/tivify/app/ui/components/TvFocusModifiers.kt`, `ui/epg/EpgScreen.kt`, `ui/player/PlayerScreen.kt`, `ui/channels/ChannelsScreen.kt`. Compose/EPG/player patterns; 0 stars, 25 issues, limited Android unit tests, CodeQL passed but Trivy failed in latest visible scans. Avoid its Hilt/Retrofit/Go/Postgres/Redis stack.
- [Streamwala](https://github.com/rijoth/streamwala), GPL-3.0, revision `dad854b2a8fc59003f9e4a1fc21f348ef5c075f7`: remote-first layout and D-pad/guide behavior. Tiny project (1 star), no meaningful automated test suite found. Use as a visual/interaction reference.
- [NightStream](https://github.com/mihakim2/NightStream), MIT, revision `09d57eaeb065bf902113db4dc26cb803868932fe`: proxy and playlist-handling ideas. 0 stars, no CI/test suite found, last commit April 2026. Research reference only.
- [LibreTV](https://github.com/LibreSpark/LibreTV), AGPL-3.0, revision `31e9dafa137fe1d82e5d13307195d7be571d6337`: discovery/catalog presentation concepts. Large and active (28,575 stars; 26 open issues), but AGPL and third-party content/provider integrations require careful review. Do not copy provider bypasses or assume media-source rights.

**Existing overlap:** our Python project already has M3U/Xtream/Stalker parsers, compatibility fixtures, playlist/source stores, expiration-aware snapshots, source security tests, EPG tooling, and catalog eligibility logic. The Android branch currently has only a small Compose foundation; it is not yet the integrated Discover/Watch product. Keep IPTV-Discovery independent from Fli.cx TV.

### P1 — pod2m4b

#### 1. Audiobookshelf — GPL-3.0

- Repository: https://github.com/audiobookshelf/audiobookshelf
- Inspected revision: `d590a580e8` (2027-01-01).
- Maintenance: 15,547 stars, 1,211 open issues; active on the audit date.
- Relevant implementation:
  - `server/scanner/PodcastScanner.js`
  - `server/managers/PodcastManager.js`
  - `server/utils/podcastUtils.js`
  - `server/models/PodcastEpisode.js`
  - `server/controllers/PodcastController.js`
  - `test/server/controllers/PodcastController.test.js`
  - `test/server/managers/PodcastManagerSocketEvents.test.js`
- Test status: latest visible unit-test workflow passed and CodeQL passed on 2027-01-01; Docker image build failed in the same window.
- Dependency/maintenance risk: GPL-3.0, Node 24+ server with a substantial Express/SQLite/FFmpeg ecosystem. Its server model is not a good fit for a single-user Termux conversion tool.
- Port: podcast lifecycle and metadata edge-case scenarios, interrupted-download/resume expectations, and behavior-level test cases only. Do not port server code or replace our publisher-first recovery pipeline.

#### 2. m4b-tool — MIT

- Repository: https://github.com/sandreas/m4b-tool
- Inspected revision: `68f12111e37a589b74ee1b3e2aa73248f4003da3` (2025-05-08).
- Maintenance: 1,596 stars, 56 open issues; no recent commit or visible GitHub Actions test runs at audit time. README notes that release 0.4.2 is old and that newer fixes are in a pre-release.
- Relevant implementation:
  - `src/library/Audio/Chapter.php`
  - `src/library/Audio/ChapterCollection.php`
  - `src/library/Audio/Tag/ChaptersTxt.php`
  - `src/library/Audio/Tag/AdjustTooLongChapters.php`
  - `src/library/Chapter/ChapterHandler.php`
  - `src/library/Chapter/ChapterShifter.php`
  - `tests/M4bTool/Chapter/ChapterHandlerTest.php`
  - `tests/M4bTool/Chapter/ChapterMarkerTest.php`
  - `tests/M4bTool/Audio/Tag/AdjustChaptersByGroupLogicTest.php`
- Test status: meaningful PHPUnit test files exist, but no recent CI result was available.
- Dependency/maintenance risk: PHP wrapper with FFmpeg/mp4v2 and a sizable composer dependency graph; maintenance is slow. Not a runtime fit for Python/Termux.
- Port: use chapter normalization, offset/length, duplicate-boundary, and metadata round-trip cases as a test-design reference. Preserve our exact-source-hash binding and production chapter approval gate.

**Existing overlap:** pod2m4b already has publisher-first chapter discovery, Podcasting 2.0/Podlove ingestion, public transcript adapters, stable resumable Whisper chunks, reviewed chapter artifacts, strict production gates, and extensive Python regression tests. No alternate conversion engine is proposed.

### P1 — The Comedy Lab

#### 1. ComedyCompanion — GPL-3.0

- Repository: https://github.com/dereksweet/ComedyCompanion
- Inspected revision: `7a8292bd1284a5ee687d200029e6c04d0fe04270` (2018-03-20).
- Maintenance: 25 stars, 2 open issues; source is old despite later repository metadata updates.
- Relevant implementation:
  - `src/actions/jokeActions.js`
  - `src/actions/setListActions.js`
  - `src/reducers/joke.js`
  - `src/reducers/set_list.js`
  - `src/reducers/set_list_list.js`
  - `src/actions/showActions.js`
  - `__tests__/index.android.js`
- Test status: only minimal React Native starter-style test files were found; no current Actions test pipeline.
- Dependency/maintenance risk: GPL-3.0 and an old React Native stack. Do not transplant its application or dependencies.
- Port: use its separation of joke, set-list, show, and list actions as a domain-model checklist. Implement in our existing JavaScript/local-first model with tests for preserving originals, ordering, timing, and set composition.

#### 2. Comedy Writers Room — no license declared

- Repository: https://github.com/talsraviv/comedy-writers-room
- Inspected revision: `14b356c2577d50f15c52f2d1b1816deb5af19c9f` (2026-01-21).
- Maintenance: 13 stars, no open issues; small demonstration repository.
- Relevant implementation: `writer-prompt.md`, `audience-enthusiast-prompt.md`, `audience-overthinker-prompt.md`, `audience-skeptic-prompt.md`.
- Test status: no automated tests or CI workflow found.
- License/dependency risk: no license file or declared license found. Do not copy prompt text or code.
- Port: independently implement the underlying workflow: one writer, three distinct reviewer perspectives, evidence-based notes, and a bounded revision round. Preserve the user's voice and original material; label simulated audience feedback as hypotheses, not actual audience results.

**Existing overlap:** our `app/frontend/workshop-core.js` and `tests/test_workshop_core.mjs` already preserve raw observations, create distinct investigation routes, record feedback separately, and retain provenance. Extend that foundation rather than introducing a second joke database or an unbounded agent loop.

### P1 — Fli.cx TV

#### 1. Streamyfin — MPL-2.0

- Repository: https://github.com/streamyfin/streamyfin
- Inspected revision: `2905f3c991699f4b8f16a322c6bb6bfdbef5c393` (2027-01-01).
- Maintenance: 5,487 stars, 271 open issues; highly active.
- Relevant implementation:
  - `app/(auth)/player/direct-player.tsx`
  - `components/video-player/controls/Controls.tv.tsx`
  - `components/video-player/VideoPlayerView.tsx`
  - `components/PlayButton.tsx`
  - player and TV-specific component tests under `components/video-player/` and `components/`
- Test/security status: extensive unit/performance tests; latest visible Trivy scan passed and CodeQL was in progress at audit time.
- Dependency/maintenance risk: Expo/React Native app with Jellyfin SDK and multiple native player integrations. MPL-2.0 file-level copyleft obligations apply to copied/modified covered files. Not a drop-in dependency for our Kotlin Activity/WebView app.
- Port: interaction requirements and test cases for remote navigation, playback state, subtitle/track selection, error recovery, and player dismissal. Implement natively only where it fits the WebView-first architecture.

#### 2. TIVIFY — MIT

- Repository: https://github.com/AntonioVVilla/tivify
- Inspected revision: `757c555b5a2804b491739f306c34017dac5f3e4a` (2026-04-22).
- Maintenance: 0 stars, 25 open issues; small/low-adoption project.
- Relevant implementation:
  - `android/app/src/main/java/com/tivify/app/ui/components/TvFocusModifiers.kt`
  - `android/app/src/main/java/com/tivify/app/ui/channels/ChannelsScreen.kt`
  - `android/app/src/main/java/com/tivify/app/ui/epg/EpgScreen.kt`
  - `android/app/src/main/java/com/tivify/app/ui/player/PlayerScreen.kt`
  - `android/app/src/test/java/com/tivify/app/util/RetryUtilTest.kt`
  - `android/app/src/test/java/com/tivify/app/data/api/ModelsTest.kt`
- Test/security status: a few Android unit-test classes and broad Go backend tests; latest visible CodeQL passed, Trivy failed in December 2026.
- Dependency/maintenance risk: Compose + Hilt + Retrofit + Media3 plus a Go/Postgres/Redis backend. Avoid importing its backend or dependency stack.
- Port: focus feedback and player-control state patterns as reference only. Our current Fli.cx app uses classic Android Views/WebView, so a Compose-only modifier is not a direct code port.

**Existing overlap:** Fli.cx already has an in-app WebView, cookie/session handling, popup support, D-pad pointer overlay, URL scheme policy, and a URL policy unit test. Its Gradle file currently has no Media3 dependency. Latest Android build workflow failed on 2026-12-30. Fix the current build and verify WebView navigation/session behavior before adding a native HLS handoff.

### P1 — AI Collaboration OS / shared engineering process

There is no dedicated AI Collaboration OS repository at this audit date. Keep the process as portfolio documentation and project-specific scripts until a dedicated home is deliberately established.

#### 1. Paca — Apache-2.0

- Repository: https://github.com/Paca-AI/paca
- Inspected revision: `033bb80b929aa96705a0d28468820f52139d9a36` (2027-01-01).
- Maintenance: 2,263 stars, 30 open issues; active.
- Relevant implementation:
  - `apps/cli/internal/runner/permission_test.go`
  - `apps/cli/internal/runner/session_scope_test.go`
  - `apps/cli/internal/runner/sessionstore_test.go`
  - `apps/e2e/tests/cli/agent.spec.ts`
  - `apps/e2e/features/projects/agents.feature`
  - `.github/workflows/ci.yml`
  - `AGENTS.md`
- Test status: latest visible CI and PR-evidence workflows passed on 2027-01-01; extensive CLI and E2E tests.
- Dependency/maintenance risk: large multi-service Go/TypeScript agent platform. Do not deploy it as our project manager.
- Port: explicit permission boundaries, human approval for consequential actions, session-scoped context, evidence artifacts, and independent verification patterns.

#### 2. Activepieces — MIT core; separately licensed Enterprise areas

- Repository: https://github.com/Activepieces/activepieces
- Inspected revision: `8fc319b517e57ca716d3a937f434454d2c5b00cc` (2026-12-31).
- Maintenance: 26,422 stars, 1,002 open issues; active.
- License: root LICENSE grants MIT for content outside the Enterprise directories; `packages/ee/` and the specified EE API path have a separate license. Check the exact path before any reuse.
- Relevant implementation:
  - `.agents/skills/debug-failed-run/SKILL.md`
  - `.agents/skills/analyze-logs/SKILL.md`
  - `.agents/skills/mcp-builder/SKILL.md`
  - `.agents/skills/triage-dependabot-alerts/SKILL.md`
  - `.github/workflows/e2e.yml`, `.github/workflows/ci.yml`
- Test/security status: latest E2E-related runs were marked `action_required`, not pass or fail. Security and quality workflows exist. No claim of a clean dependency-alert backlog.
- Dependency/maintenance risk: very large TypeScript monorepo with Enterprise-only sections and substantial runtime infrastructure. Do not adopt its platform.
- Port: portable skill/checklist ideas for failed-run diagnosis, log analysis, dependency-alert triage, MCP tool evaluation, and evidence-backed CI repair. Remove all assumptions tied to Activepieces' private DevOps infrastructure.

## Receiving-project baseline and current blockers

| Project | Existing implementation already present | Current verification snapshot |
|---|---|---|
| pod2m4b | Publisher-first chapter sources, public transcript adapters, Podlove/PSC, reviewed chapter artifacts, resumable Whisper chunks, FFmpeg M4B pipeline; many focused regression tests. | Latest visible Python regression workflow passed on 2027-01-01. |
| IPTV-Discovery | Python M3U/Xtream/Stalker parsers, EPG tools, playlist/source stores, source-expiration snapshots, security and compatibility tests; native Compose foundation on branch `android/native-foundation-debug-apk`. | Python 3.11/3.12/3.13 checks passed; Android debug APK workflow failed on 2027-01-01. Draft PR #30 remains open. |
| Midwest HR Job Hunter | Seven ATS families, source catalog, publication-date and salary normalization, response-size/retry guards, deduplication and eligibility rules; native Compose foundation. | Python and browser smoke checks passed on 2027-01-01; Android debug APK workflow failed. Draft PR #154 remains open. |
| The Comedy Lab | Product specification, workshop core, source-preserving investigation routes, feedback and local prototype tests. | Main-branch CI had legacy HTML/data-audit failures in the latest visible historical run; PR #19 is an artifact-only draft. |
| Fli.cx TV | Kotlin Activity/WebView, in-app HTTP(S) policy, cookie/session handling, popups, D-pad pointer overlay, URL policy tests. | Android build workflow failed on 2026-12-30. |
| AI Collaboration OS | No dedicated repository; existing operating directives and per-project GitHub/CI workflows. | Process is documented here; no separate application or service is required. |

## Immediate implementation order

1. **HR — P0:** compare ATS Scrapers' Greenhouse/Workday/Ashby/Lever tests to our existing fixtures; port only a missing 429/Retry-After or provider-edge-case regression test, then fix behavior only if the test exposes a real gap. No new ATS dependency.
2. **IPTV — P0:** select IPTVnator's XMLTV/EPG and remote-navigation edge cases; add equivalent tests to the existing Python suite, then implement the Compose Discover/Watch slice on the current Android branch. Do not port OpenIPTV's parser.
3. **Comedy Lab — P1:** add a bounded, independent writer/reviewer feedback cycle to the current workshop model, with user-owned material and clear separation between observed feedback and simulated critique.
4. **Fli.cx — P1:** repair the current Android build first; then test internal navigation, popup lifecycle, and session restoration before any Media3 addition.
5. **pod2m4b — P1:** select one chapter metadata round-trip edge case from m4b-tool and add a regression test to our existing FFmpeg/ffprobe verification.
6. **AI OS — P1:** formalize the shared audit template, approval gates, and evidence record. Do not add a new automation platform.

Every port must be a separate, reviewable commit/PR on the receiving project's existing branch. No project merges to `main` without explicit approval.


## Implementation log

- **2027-01-01 — HR retry behavior:** [PR #156](https://github.com/jaykidd13/midwest-hr-job-hunter/pull/156) adds focused 429/Retry-After regression tests inspired by the ATS Scrapers fixture corpus. Python tests, browser smoke tests, and Python security checks passed. No runtime dependency or copied upstream code was added.
- **2027-01-01 — HR Android build repair:** commit `15fb45b70c5e1ee904faebe3f1a1a6d0a2fce31e` aligns Java and Kotlin targets at JVM 17 on the existing Android branch. Debug APK job passed and uploaded `midwest-hr-job-hunter-debug-apk` (9,046,231 bytes). Draft PR #154 remains unmerged.
- **2027-01-01 — IPTV Android build repair:** commit `448c650a658bfc76282c17ade9db475c26fea977` applies the same Java/Kotlin JVM 17 alignment on the existing Android branch. Python validation passed on 3.11, 3.12, and 3.13; Android APK build was still running at the time of this log update. Draft PR #30 remains unmerged.


- **2027-01-01 — pod2m4b held-episode identities:** PR #152 now prints a compact `HELD[index]` line for each unmatched episode, preserving title/GUID and a safe enclosure host/path hint while omitting URL query strings and fragments. Regression tests cover missing identifiers and secret-query redaction. All four Python versions (3.11–3.14) passed.
- **2027-01-01 — IPTV-Discovery Android playlist slice:** PR #30 now includes Android Storage Access Framework import for user-selected M3U files, bounded 5 Mi-character text parsing, local persisted URI access, channel search, group/TVG ID filtering, and local favorites. This is a real import/browse flow, not just a landing screen. Python validation passed; Android unit/build job was still running at the time of this update.
- **2027-01-01 — Fli.cx TV CI repair:** [PR #1](https://github.com/jaykidd13/flicx-tv/pull/1) fixes the verified CI failure: setup-android was requesting the removed SDK package `tools`. It now installs explicit supported SDK packages. Source acceptance checks, JVM unit tests, debug APK assembly, package integrity checks, and artifact upload all passed. The installable ABI-neutral debug APK artifact is 821,247 bytes.
- **2027-01-01 — The Comedy Lab:** [PR #20](https://github.com/jaykidd13/The-Comedy-Lab/pull/20) links observed performance feedback to an exact immutable bit version and records set order, crowd context, and confidence. CI passed and the Android debug APK artifact was produced (3,843,112 bytes).
- **2027-01-01 — HR qualification and mobile proof:** PR #153's HRIS responsibility gate passed Python, browser, and live-source/disposable-database checks. PR #154 produced a debug APK artifact (9,046,231 bytes). PR #156's Retry-After regression tests passed Python, browser, and security checks. PR #155's audit/process documentation passed Python and security checks.
