# A-9 device flow and rotation: desk research for #28 questions 5, 6 and 9

| Item | Value |
|---|---|
| Date | 2026-12-13 |
| Scope | Issue #28, questions 5 (phishing), 6 (theft-detection false positives), 9 (device route abuse). Desk research only: no live test. Questions 1–4, 7, 8 need live checks in Data Studio (E-entries in `research.md` §7.8). |
| Design read | #26 AD-202..AD-211 as of 2026-12-13. Important: AD-205 replaces the issue body's "creating a code needs the old token". `POST /v1/device` now needs the gallery script's Google identity token (`ScriptApp.getIdentityToken()`, scopes `openid` and `email`). The API approves a code only when the identity-provider login email equals that Google email (`DEVICE_BINDING=google_email`, default; `off` is an opt-out). |
| File note | `research/docs/` had only `research.md`. This is the first separate note. Move its facts into `research.md` (LS- or E-rows) if the house style wants one file. |
| Sources | Every claim has a URL. "Inference" marks my own reasoning. Prices are list prices for us-central1 on 2026-12-13. |

## Q5. Phishing

### Short answer

Yes, the Google-email binding stops the classic attack. In the classic attack, the attacker starts the flow and the victim approves the attacker's code. With the binding, the code carries the attacker's Google email, the victim logs in with the victim's email, and the approval fails.

One real gap remains: **token harvest and replay**. The connector sends the viewer's Google identity token to the API URL that the viewer typed. A hostile URL therefore receives a valid token for the victim (correct `aud`, victim's email). The attacker can replay that token to the real `POST /v1/device` for up to one hour, and then phish the victim to approve that code. The binding passes, because both emails are the victim's.

The API **must** check `aud` against the gallery script's OAuth client ID. Without that check, any Google "Sign in with Google" app that the victim uses gives the attacker a token with the victim's email.

### Evidence

- The classic attack. The attacker "generates a legitimate device code request and tricks the target into entering it into a legitimate sign-in page" ([Microsoft, Storm-2372, 2025-02-13](https://www.microsoft.com/en-us/security/blog/2025/02/13/storm-2372-conducts-device-code-phishing-campaign/)). The 2026 variant creates the code only when the victim opens the phishing page, so the code lifetime does not help. It sends the victim's email address as a hint and polls every 3–5 seconds ([Microsoft, 2026-04-06](https://www.microsoft.com/en-us/security/blog/2026/04/06/ai-enabled-device-code-phishing-campaign-april-2026/)). Microsoft's first advice is "blocking device code flow wherever possible" (same source).
- RFC 8628 §5.4 (Remote Phishing): a flow can start "on a device in the attacker's possession". The server SHOULD inform the user and SHOULD display information about the device. A short code lifetime does not stop a phisher who works in real time ([RFC 8628 §5.4](https://www.rfc-editor.org/rfc/rfc8628#section-5.4)). With `verification_uri_complete` "it is particularly important to confirm that the device is in the user's possession" ([RFC 8628 §3.3.1, §5.4](https://www.rfc-editor.org/rfc/rfc8628#section-3.3.1)).
- RFC 8628 §5.1: rate-limit user-code attempts; an 8-character base-20 code needs about 5 attempts per code lifetime ([RFC 8628 §5.1](https://www.rfc-editor.org/rfc/rfc8628#section-5.1)). Inference: the binding also defeats user-code guessing. A guessed code belongs to another Google account, so approval fails.
- Audience. The Google verification guide says `aud` must equal one of your client IDs. "This check is necessary to prevent ID tokens issued to a malicious app being used to access data about the same user" ([Verify Google ID tokens](https://developers.google.com/identity/sign-in/web/backend-auth)).
- Audience of Apps Script tokens. The token's `aud` is the OAuth client ID of the script's Google Cloud project; a different Apps Script project had a different ID (E-44 in `research.md`; LS-54, LS-61). Google's guide tells receivers to add "the script's client ID" as allowed audience ([Apps Script to Cloud Run](https://developers.google.com/apps-script/guides/services/cloud-run)). The `getIdentityToken()` reference does not document `aud` ([ScriptApp](https://developers.google.com/apps-script/reference/script/script-app#getIdentityToken())).
- Can another script mint the same `aud`? Only through the same Google Cloud project. A default project belongs to one script and cannot be shared. Several scripts can share a **standard** project, but switching a script to a project needs the "Project Browser and OAuth Config Editor roles" on it ([Cloud projects for Apps Script](https://developers.google.com/apps-script/guides/cloud-platform-projects)). Inference: only people with those roles on the gallery's project can mint gallery-audience tokens. That is the gallery owner, so protect that project's IAM.
- Email trust. Google is authoritative for the email only for `@gmail.com` addresses, or when `email_verified` is true and `hd` is set (Workspace). For other addresses "ownership of the third party email account may have since changed". Google recommends `sub`, not email, as key ([Verify Google ID tokens](https://developers.google.com/identity/sign-in/web/backend-auth)). Microsoft: "Never use claims like `email`, `preferred_username` or `unique_name`" for access decisions, because admins or users can control them ([Entra claims validation](https://learn.microsoft.com/en-us/entra/identity-platform/claims-validation)).
- The connector sends to a viewer-chosen URL. `urlFetchWhitelist` needs a full domain and allows one leading-subdomain wildcard at most ([Allowlist URLs](https://developers.google.com/apps-script/manifest/allowlist-url)). Inference: a gallery connector for "any API URL" (O-02) cannot restrict where the token goes, unless operators register their domains in the manifest.

### Residual attacks

1. **Harvest and replay (main gap).** The attacker persuades the victim to enter an attacker URL in the gallery connector ("use this API"). The script sends the victim's Google token there. The attacker replays it within the hour to the real API, gets a code bound to the victim's email, and phishes the victim to approve. The victim must do two things (use the hostile URL, then approve a code). That is harder than the classic attack, but not impossible.
2. **`DEVICE_BINDING=off`.** The full classic attack works. This is the operator's choice; the docs must say so.
3. **Missing `aud` check** (implementation bug). Any Google ID token for the victim works. A test in `make check` must reject a wrong `aud`.
4. **Non-authoritative emails.** A consumer Google account on a non-Gmail, non-Workspace address (no `hd`) can belong to an earlier owner of that address. Inference: low risk, but real for reused addresses.
5. **Identity-provider email claim.** AD-203 uses the IdP `email` claim. A wrongly configured IdP (for example a multi-tenant app that accepts any tenant) lets an attacker set any email. That breaks all of A-9, not only the device flow. Pin issuer and tenant.
6. **Victim approves own-email code without reason.** The approval page cannot tell a replayed code from a real one, because both show the victim's email.

### Recommendation for #26

- AD-205/AD-206: state that the API checks `iss`, `exp`, signature, **`aud` = gallery client ID** (configurable list), `email_verified` true, and keys limits on `sub`. Add a `make check` test for wrong `aud`.
- AD-205: shrink the replay window. Accept a Google token on `POST /v1/device` only if `iat` is at most 5 minutes old. Allow one open code per `sub` (a new start cancels the old one) instead of five. Inference: then a replayed code is visible to the victim, because the victim's own connector start kills it, or the attacker's start kills the victim's.
- AD-204: on the approval page show the start time, the client IP country of the start request, and text such as "Approve only if you just clicked this link inside Data Studio". Do not pre-fill the code from the link, or show the code and ask the user to compare (RFC 8628 §3.3.1).
- Operator docs: name the harvest risk; recommend that organisations publish their own connector deployment with `urlFetchWhitelist` set to their API domain where they can.
- Optional later: require `hd` for `google_email` binding when the operator sets an allowed domain.

## Q6. Theft-detection false positives

### Short answer

Two browsers, parallel charts and the Data Studio cache do not resend an old token after the grace period. The main false positive is a **lost rotation response**: the API rotates, but the connector never writes the new token. Then the next request (maybe a day later) sends the old token and the API revokes the viewer. A slow `getData` makes this likely, because the new token arrives in the header of the slowest response. Scheduled delivery uses the schedule sender's credentials, so it shares that user's store; it is not a separate copy (needs a live check).

### Evidence

- Store. User properties belong to "the current user of a script"; properties are never shared between scripts ([Properties service](https://developers.google.com/apps-script/guides/properties)). They live on Google's servers, so every browser of the same Google user reads the same value (inference from the same page: storage is per script and user, not per device).
- Reads return "a copy of the stored data, not a live view" ([Properties service](https://developers.google.com/apps-script/guides/properties)). The page says nothing on concurrency or propagation delay.
- Execution limits. One Apps Script execution runs at most 6 minutes; Properties read/write quota is 50,000/day (consumer) or 500,000/day (Workspace) ([Apps Script quotas](https://developers.google.com/apps-script/guides/services/quotas)). `UrlFetchApp` default timeout is 360 s ([UrlFetchApp](https://developers.google.com/apps-script/reference/url-fetch/url-fetch-app)). Inference: a parallel chart reads the token at its start and sends it within 6 minutes. It therefore falls inside the 10-minute grace, as long as the rotating execution writes promptly.
- `LockService.getUserLock()` "prevents the current user from concurrently running a section of code" ([LockService](https://developers.google.com/apps-script/reference/lock/lock-service)). It can serialise the read-rotate-write step per user.
- Data Studio cache. It stores query results; it reuses them for a query "that it has seen before" while the freshness threshold applies. With viewer's credentials each viewer has an own cache ([Data freshness](https://docs.cloud.google.com/looker/docs/studio/manage-data-freshness)). Inference: a cache hit runs no `getData`, so no token is sent; a cache miss runs the connector, which reads the current token.
- Retries. The connector docs mention neither time limits nor retries for `getData` ([Build a connector](https://developers.google.com/looker-studio/connector/build)). Inference: any Data Studio retry re-runs the connector, which re-reads `UserProperties`, so it sends the current token. Not verified.
- Scheduled delivery. "Schedules run by using the credentials and permissions of the user who last saved the schedule" ([Schedule report delivery](https://docs.cloud.google.com/looker/docs/studio/schedule-automatic-report-delivery)). Inference: with viewer's credentials the connector runs as the sender, so it reads the sender's `UserProperties`. Not verified for community connectors. A schedule cannot complete a device flow, so it fails after the sender's idle limit or revocation.
- RFC 9700 §4.14.2: on reuse the server "cannot determine which party submitted the invalid refresh token", so "it will revoke the active refresh token", at the "cost of forcing the legitimate client to obtain a fresh authorization grant" ([RFC 9700 §4.14.2](https://www.rfc-editor.org/rfc/rfc9700#section-4.14.2)). It says nothing about grace windows or false positives. RFC 6819 §5.2.2.3 describes the same rotation idea ([RFC 6819](https://www.rfc-editor.org/rfc/rfc6819#section-5.2.2.3)).
- Okta: grace period 0–60 s, default 30 s. Reason: new tokens "might not reach the client app" on poor networks. Reuse after it revokes the newest token ([Okta refresh tokens](https://developer.okta.com/docs/guides/refresh-tokens/main/)).
- Auth0: "Rotation Overlap Period" (`leeway`), disabled by default, to avoid "concurrency issues" and network retries. Only the previous token may be reused; the token before it triggers breach detection ([Auth0 configure rotation](https://auth0.com/docs/secure/tokens/refresh-tokens/configure-refresh-token-rotation); [Auth0 rotation](https://auth0.com/docs/secure/tokens/refresh-tokens/refresh-token-rotation)).

### False-positive cases

| Case | Old token after grace? | Why |
|---|---|---|
| Two browsers, same Google user | No | One server-side store per user and script. |
| Parallel charts on one load | No, if the writer writes at once | Each execution is under 6 min; grace is 10 min. |
| Data Studio cache hit | No | No `getData` runs. |
| Data Studio retry | Probably no | Retry re-runs the connector and re-reads the store. Not documented. |
| Scheduled delivery | No (if it runs as sender) | Same store as the sender's interactive use. Live check needed. |
| **Lost rotation response** | **Yes** | API rotated, but the execution hit the 6-min limit, the fetch timed out, Data Studio stopped waiting, or the connector threw before the write. Next use sends the old token. |
| Connector caches the token (`CacheService`) | Yes | A stale cached copy outlives the write. Do not cache it. |

### Residual risks

- Lost responses revoke honest viewers. The viewer then needs a device-flow re-login. That is safe but annoying, and it trains users to approve codes (helps Q5 phishing).
- A 10-minute grace is 10–20 times longer than Okta's maximum. A thief who uses the old token inside the grace gets the same new token, and detection happens only later (inference).

### Recommendation for #26

- AD-207: count reuse as theft **only if the successor token was already used** at least once. If the successor was never seen, return the same successor again (idempotent rotation). This removes the lost-response case and keeps RFC 9700 detection for real parallel use. Inference; not in RFC 9700, Okta or Auth0 docs.
- AD-207: rotate on a small, fast call, not on the data response. Let the connector call `POST /v1/token/rotate` (or rotate on `getSchema`/a cheap ping) before `getData` when the token is older than `TOKEN_ROTATE_MINUTES`, and write the result at once under `LockService.getUserLock()`.
- AD-207: shorten the grace to about 2 minutes once the rotation is a fast separate call; keep 10 minutes only if live tests (#28 Q2) show long gaps.
- #28 live test: confirm that a scheduled delivery with viewer's credentials runs the connector as the schedule sender.

## Q9. Abuse of `POST /v1/device`

### Short answer

If the API verifies the Google token before any Firestore call, an invalid-token flood costs only Cloud Run: about USD 1.40 per million requests, and the first 2 million requests per month are free. A flood with **valid** tokens needs real Google accounts that ran the gallery script; a per-`sub` limit then caps Firestore work per account. The limit costs about 1 read and 1–2 writes per accepted start, about USD 2–3 per million starts. Cloud Armor adds about USD 25 per month and keys rate limits on IP, but Apps Script calls come from a shared Google IP pool. App Check does not apply. Neither is needed in v1.

### Evidence

- Firestore Standard, us-central1, per 100,000: reads USD 0.03, writes USD 0.09, deletes USD 0.01, TTL deletes USD 0.01. Free per day: 50,000 reads, 20,000 writes, 20,000 deletes; only for one database per project. A query costs at least one read, even with no results ([Firestore pricing](https://cloud.google.com/firestore/pricing)).
- Cloud Run, request-based billing, us-central1: CPU USD 0.000024 per vCPU-second, memory USD 0.0000025 per GiB-second, USD 0.40 per million requests. Free per month: 180,000 vCPU-seconds, 360,000 GiB-seconds, 2 million requests. Requests "denied by IAM policy are not billed" ([Cloud Run pricing](https://cloud.google.com/run/pricing)); this public route cannot use IAM.
- Verification time: 30–40 ms with cached Google certificates (E-44 in `research.md`).
- Inference, cost of 1 million invalid-token requests (1 vCPU, 512 MiB, 40 ms each, no concurrency sharing): CPU 40,000 vCPU-s = USD 0.96; memory 20,000 GiB-s = USD 0.05; requests USD 0.40. Total about USD 1.40, inside the free tier for small volumes. Concurrency lowers it.
- Max instances is "a cost-safety limit"; Google suggests starting with 3 ([Max instances](https://docs.cloud.google.com/run/docs/configuring/max-instances)).
- RFC 6819 §4.4.1.11 and §4.4.1.12: limit tokens per user and rate-limit clients with many invalid requests ([RFC 6819](https://www.rfc-editor.org/rfc/rfc6819#section-4.4.1.11)).
- Cloud Armor rate limiting "is enforced on load balancers at the network edge". Keys include IP, HTTP header, cookie, path, XFF IP, region and others ([Cloud Armor rate limiting](https://docs.cloud.google.com/armor/docs/rate-limiting-overview)). Cloud Run needs a serverless NEG behind an Application Load Balancer for this ([Serverless NEGs](https://docs.cloud.google.com/load-balancing/docs/negs/serverless-neg-concepts)). To stop bypass, set ingress to "internal and Cloud Load Balancing"; then the `run.app` URL is closed to the internet ([Cloud Run ingress](https://docs.cloud.google.com/run/docs/securing/ingress)).
- Cost: Cloud Armor USD 5 per policy and USD 1 per rule per month, USD 0.75 per million requests ([Cloud Armor pricing](https://cloud.google.com/armor/pricing)). Global forwarding rules: USD 0.025 per hour for the first 5, about USD 18 per month ([Load balancing pricing](https://cloud.google.com/load-balancing/pricing)).
- Apps Script fetches "originate from a set pool of IP ranges" ([UrlFetchApp](https://developers.google.com/apps-script/reference/url-fetch/url-fetch-app)). Inference: an IP key in Cloud Armor groups all honest viewers with the attacker; a header key is attacker-controlled. So Cloud Armor cannot key on the Google account, which is what matters here.
- App Check providers: DeviceCheck, App Attest, Play Integrity, reCAPTCHA Enterprise; a custom provider needs "your own attestation techniques" and a backend that mints tokens ([App Check](https://firebase.google.com/docs/app-check); [Custom provider](https://firebase.google.com/docs/app-check/custom-provider)). Inference: Apps Script runs server-side with no device or browser attestation. A custom provider would only re-wrap the Google identity token, which the API already verifies.

### Cost per accepted start (inference, us-central1)

| Step | Firestore ops | Cost per million |
|---|---|---|
| Invalid Google token: 401 | none | USD 0 Firestore (Cloud Run only) |
| Per-`sub` limit check in a transaction on `device_limits/{sub}` | 1 read + 1 write | USD 1.20 |
| Store device code | 1 write | USD 0.90 |
| TTL delete of code and limit doc | 2 TTL deletes | USD 0.20 |
| Rejected by limit | 1 read | USD 0.30 |

So an accepted start costs about USD 2.30 per million, and a rejected one about USD 0.30 per million. With one open code per `sub` (Q5 advice), the code document can be keyed by `sub` itself: the limit check and the code write merge into one read and one write.

### Residual risks

- A replayed token is valid for one hour (E-44). One harvested token can drive many starts unless the limit is per `sub`, not per token.
- Polling (`POST /v1/token` with device code) also costs a read per poll. RFC 8628 §3.5 sets a 5-second default interval and `slow_down` ([RFC 8628 §3.5](https://www.rfc-editor.org/rfc/rfc8628#section-3.5)). Here the connector polls only on reload, so the risk is small.
- An attacker can still burn the free Cloud Run tier and raise costs; `max-instances` caps the worst case, at the price of availability for honest viewers during an attack.

### Recommendation for #26

- AD-206: keep "verify Google token before any Firestore call". Make it explicit that `DEVICE_BINDING=off` still requires a valid gallery-audience token on this route.
- AD-206: key limits on Google `sub`; prefer one open code per `sub` (document id = hash of `sub`), plus a small in-memory per-instance limiter to save Firestore reads during floods.
- AD-206: set Cloud Run `max-instances` in `examples/operator/` (#22) as the cost ceiling.
- AD-206: no Cloud Armor and no App Check in v1. Mention Cloud Armor in operator docs as an option for operators who already run an external load balancer.

## Not checked

- No live test. Scheduled-delivery identity, Data Studio retries and `UserProperties` propagation between parallel executions stay open for #28 questions 1, 2 and 4.
- Firestore pricing for European regions and multi-regions did not load; us-central1 only.
- Whether Google ID tokens carry a `jti` that could make each token one-use was not checked.
