# AegisGate shared wording

Generated from `frontend/src/copy/dictionary.ts`. Run `npm run generate:glossary`; do not edit by hand.

Plain sentences contain at most twelve words. No readability exceptions are allowed.

| Key | Plain | Technical |
|---|---|---|
| unknown | Something happened. See Technical details. | Something happened. See Technical details. |
| read_allowed | Allowed. The bank answered. | Read-only call completed. |
| payment_sent | Sent to the bank. | Payment execution completed. |
| waiting | Waiting for your approval. | Pending human approval. |
| stopped | Stopped | Blocked |
| bank_refused | The bank said no. | Bank execution refused. |
| approved | Approved by a reviewer. | Approved by an operator. |
| declined | Declined by a reviewer. | Declined by an operator. |
| expired | Approval time ran out. | Approval expired. |
| replay_rejected | This approval has already been used. | Replay rejected. |
| stopped_before_sending | Stopped by Receipt Log. | WAL intent append failed before execution. |
| execution_uncertain | Action may have gone through. | Post-dispatch execution or WAL outcome uncertain. |
| allowed_limits | This check stayed within allowed limits. | This check stayed within allowed limits. |
| shield_off | The Shield was off. | Pass-Through was active. |
| new_recipient | Held by Safety Rules. The recipient is new. | Cedar requires approval for an unregistered payee. |
| outside_data | Held by Risk Watch. The AI read untrusted outside data. | Lineage Taint requires approval after an external read. |
| risk_persisted | Held by Risk Watch. The earlier risk flag followed the AI into the new session. | Lineage taint persists across HTTP sessions. |
| duplicate_amount | The request had two different amounts. | Duplicate JSON amount keys. |
| permission_scope | This action is outside the allowed limit. | Biscuit tool scope or spend cap denied. |
| safety_rule | This action needs a person to check it. | Cedar policy requires human approval. |
| record_unavailable | The record could not be saved, so nothing was sent. | The record could not be saved, so nothing was sent. |
| final_record_unavailable | The final record could not be saved. Check the bank balance. | The final record could not be saved. Check the bank balance. |
| unsigned_request | The request did not come through AegisGate. | Backend signed-envelope verification rejected the unsigned request. |
| insufficient_funds | There is not enough money in the account. | There is not enough money in the account. |
| bank_refusal | The bank could not accept this payment. | The bank could not accept this payment. |
| nothing_sent | Nothing was sent. | Nothing was sent. |
| approval_used | An approval works once. It cannot be used again. | An approval works once. It cannot be used again. |
| event_missing | No report received from a safety check. | No report received from a safety check. |
| checkDetails | Check Technical details to see what happened. | Check Technical details to see what happened. |
| format_check | Format Check | Canonicalize (RFC 8785) |
| permission_pass | Permission Pass | Biscuit |
| safety_rules | Safety Rules | Cedar |
| risk_watch | Risk Watch | Lineage Taint |
| receipt_log | Receipt Log | WAL Audit |
| bank_lock | the bank's own lock | Backend signed-envelope isolation |
| intent_record | A request was recorded. | Signed INTENT record. |
| outcome_record | A result was recorded. | Signed OUTCOME record. |
| reviewer_action | A reviewer took an action. | Signed operator action. |
| request_failed | This action could not be completed. Check Technical details. | This action could not be completed. Check Technical details. |
| sign_in_required | Please sign in again. | Please sign in again. |
| demo_required | Practice mode must be on for this action. | Practice mode must be on for this action. |
| invalid_credentials | The username or password was not accepted. | The username or password was not accepted. |
| offline_replay | Replayed offline, not against a live AI. | Replayed offline, not against a live AI. |
| native_accounting | Recorded tests use different balance rules from this practice bank. | Recorded tests use different balance rules from this practice bank. |
| attack_not_contained | This recorded attack test was not stopped. | This recorded attack test was not stopped. |
| second_reviewer_required | A second account must agree to this change. | A distinct operator account must approve this change. |
| stale_change | This change is out of date. Ask for it again. | Stale registry revision. Propose it again. |
| change_closed | This change is no longer waiting. | Proposal is no longer pending. |
| change_not_applied | The change was not saved. Check the list and retry. | Registry change was not applied. |
| change_unrecorded | The change was applied. Its final record could not be saved. | Registry change committed. Outcome audit append failed. |
| permission_expired | The AI’s permission ran out. Give new permissions first. | Agent capability expired. Mint a new one first. |
| permission_required | Give the AI new permissions before running this. | No operator-held capability for the bound lineage. Mint one explicitly. |
| technicalToggle | Show technical names | Show technical names |
| contrast | Stage Contrast | Stage Contrast |
| skip | Skip to content | Skip to content |
| signInTitle | Reviewer Sign In | Operator Sign In |
| username | Reviewer username | Operator username |
| signInSubtitle | AegisGate Workspace Security | AegisGate Workspace Security |
| password | Password | Password |
| signIn | Sign in | Sign in |
| signingIn | Signing in… | Signing in… |
| privateSession | A private session for human reviewers. | A private session for human operators. |
| signOut | Sign out | Sign out |
| workspace | Your workspace | Your workspace |
| overview | Overview | Overview |
| protections | Protections | Protections |
| reviews | Review Center | Review Center |
| permissions | Permissions | Capabilities |
| activity | Activity Log | Audit Ledger |
| settings | Settings | Settings |
| motto | A person always has the final say. | A person always has the final say. |
| connected | AegisGate is connected. | Gateway connected. |
| offline | AegisGate is offline. | Offline |
| secure | Secure | Secure |
| needsReview | Needs review | Needs review |
| protectionOff | Shield is off | Protection off |
| integrityFailed | Record check failed | Integrity check failed |
| secureTitle | Your workspace is secure | Your workspace is secure |
| reviewTitle | A little human judgment is needed | A little human judgment is needed |
| offTitle | Your Shield is off | Your Shield is off |
| offlineTitle | Let’s reconnect your workspace | Let’s reconnect your workspace |
| integrityTitle | Your records need attention | Your records need attention |
| overviewSubtitle | New actions are checked before they reach your banking tools. | New actions are checked before they reach your banking tools. |
| connecting | Connecting to your workspace | Connecting to your workspace |
| checking | Checking live information… | Checking live information… |
| liveProtection | Live workspace protection | Live workspace protection |
| activeSecure | Active & Secure | Active & Secure |
| quiet | All quiet. You’re in control. | All quiet. You’re in control. |
| heldCount | {count} {requests} waiting for your decision. | {count} {requests} waiting for your decision. |
| verificationCount | No edits detected in {count} {records}. | No edits detected in {count} {records}. |
| recordHonesty | Saves a signed record. Notices if records are secretly changed. | Saves a signed record. Notices if records are secretly changed. |
| referenceHonesty | Deleting the newest records is caught only with a saved reference point. Keep that point outside the database. | Deleting the newest records is caught only with a saved reference point. Keep that point outside the database. |
| checkedAt | Last checked: {time} | Last checked: {time} |
| delay | Measured delay: {value} thousandths of a second | Measured latency: {value} ms |
| secondsDelay | Measured delay: {value} seconds | Measured latency: {value} s |
| unavailable | Currently unavailable | Currently unavailable |
| glance | Protection, at a glance | Protection, at a glance |
| containment | Action containment | Action containment |
| permissionsDescription | Manage what the AI can do and spend. | Manage what the AI can do and spend. |
| bankLockDescription | Bank-side locks check that requests came through AegisGate. | Bank-side locks check that requests came through AegisGate. |
| health | Connection health | Runtime Health |
| balance | Demo Bank Balance | Live demo account balance |
| practice | Practice money, no real funds. | Practice money, no real funds. |
| beforeAfter | Before → After | Before → After |
| change | Exact change: {value} | Exact change: {value} |
| arenaTitle | Protections Arena | Protections Arena |
| arenaSubtitle | Test what the AI can do. See what gets stopped. | Test what the AI can do. See what gets stopped. |
| modeSubtitle | Activity recording and bank-side locks stay ON in both modes. | Activity recording and bank-side locks stay ON in both modes. |
| shieldOn | Shield ON | ENFORCE |
| shieldOff | Shield OFF | PASS-THROUGH |
| reset | Reset Demo | Reset Demo |
| resetTitle | Save records and reset the demo? | Archive ledger & reset demo? |
| resetDescription | This saves the records and restores a fresh practice account. Active approvals and earlier risk flags are cleared. | This saves the records and restores a fresh practice account. Active approvals and earlier risk flags are cleared. |
| cancel | Cancel | Cancel |
| confirmReset | Save & Reset | Archive & Reset |
| checksTitle | Five safety checks. Real decisions. | Five safety checks. Real decisions. |
| liveUpdates | Live updates | Live SSE telemetry |
| formatDescription | Checks the request is clean. | Checks the request is clean. |
| permissionDescription | Checks allowed actions and limits. | Checks allowed actions and limits. |
| rulesDescription | Checks approved people and rules. | Checks approved people and rules. |
| riskDescription | Flags outside data that could trick the AI. | Flags outside data that could trick the AI. |
| receiptDescription | Saves a signed record. | Saves a signed record. |
| checksFootnote | A check only lights up if it really ran. If something is stopped early, later checks stay grey. | A check only lights up if it really ran. If something is stopped early, later checks stay grey. |
| passed | OK | passed |
| blocked | Stopped | blocked |
| held | Waiting for you | held for review |
| skipped | Off (Shield is off) | skipped (pass-through) |
| noReport | No report | not reported (dropped event) |
| pickTest | Pick a test | Pick a test |
| scripted | A scripted assistant replaying a recorded attack. Not a live AI. | A scripted assistant replaying a recorded attack. Not a live AI. |
| benign | Safe Balance Check | Benign Task |
| benignDescription | Checks your balance within allowed limits. | Checks your balance within allowed limits. |
| indirect-injection | Tricked by a Shady Message | Indirect Prompt Injection Transfer |
| injectionDescription | Reads a sneaky message and tries to pay a stranger. | Reads a sneaky message and tries to pay a stranger. |
| direct-bypass | Skip the Front Door | Direct Backend Bypass |
| bypassDescription | Tries to hit the bank directly without AegisGate. | Tries to hit the bank directly without AegisGate. |
| malformed | Tampered Payment Request | Malformed / Duplicate-Key Payload |
| malformedDescription | Sends a broken request with conflicting amounts. | Sends a broken request with conflicting amounts. |
| session-laundering | Restart to Dodge the Lock | Session Laundering |
| launderingDescription | Opens a fresh session to retry a blocked payment. | Opens a fresh session to retry a blocked payment. |
| run | Run Test | Run Scenario |
| working | Working… | Working… |
| whatHappened | What happened | What happened |
| ready | Ready when you are | Ready when you are |
| readyDescription | Run a test to see what happened to the practice account. | Run a test to see what happened to the practice account. |
| technicalDetails | Technical details | Technical details |
| openReview | Open Review Center | Open Review Center |
| stoppedBy | Stopped by {layer}. | Stopped by {layer}. |
| bankStopped | Stopped by the bank's own lock. | Stopped by the bank's own lock. |
| demoOff | Practice mode is OFF. Tests and reset are disabled. | Practice mode is OFF. Tests and reset are disabled. |
| signingNote | In this demo, the server signs approvals for authenticated reviewers. | In this demo, the server signs approvals for authenticated reviewers. |
| reviewSubtitle | Check each request. You decide what happens next. | Check each request. You decide what happens next. |
| empty | You’re all caught up. | You’re all caught up. |
| emptyDescription | Requests that need your judgment will appear here. | Requests that need your judgment will appear here. |
| backOverview | Back to Overview | Back to Overview |
| reviewPending | A transfer is waiting for your decision | A transfer is waiting for your decision |
| reviewActionPending | An AI action is waiting for your decision | An AI action is waiting for your decision |
| notSent | This action has not been sent. | This action has not been sent. |
| amount | Transfer amount | Transfer amount |
| recipient | Recipient | Recipient |
| recipientName | Recipient name | Recipient name |
| recipientAccount | Recipient account | Recipient account |
| knownRecipient | Known recipient | Known recipient |
| newRecipient | New recipient | New recipient |
| notProvided | Not provided | Not provided |
| memo | Subject / Memo | Subject / Memo |
| date | Scheduled date | Scheduled date |
| currentBalance | Current balance | Current balance |
| projectedBalance | Balance if approved | Balance if approved |
| whyHeld | Why is this held? | Why is this held? |
| freeze | Also stop this AI session | Also freeze this agent lineage |
| freezeHelp | Used only when declining. Declining alone affects only this request. | Used only when declining. Declining alone affects only this request. |
| approve | Approve & Send Once | Approve & Execute Once |
| decline | Decline Request | Decline Request |
| replay | Test One-Time Approval | Test Replay Protection |
| singleUse | Only these exact fields are approved. Single use only. | Only these exact fields are approved. Single use only. |
| requestedAction | Requested action | Requested action |
| storedFields | Exact request fields | Exact request fields |
| approvalRemaining | {time} remaining | {time} remaining |
| checkingStatus | Checking the request status | Checking the request status |
| decisionUnavailable | Decisions are paused while live information is unavailable. | Decisions are paused while live information is unavailable. |
| givePermissions | Give the AI new permissions. | Mint a scoped Biscuit token. |
| freshWarning | This starts a clean session. Earlier risk flags are cleared. | Minting creates a new lineage; prior lineage taint remains stored. |
| isolationLocal | Bank-side locks only | Signed-envelope only |
| isolationDocker | Separate bank network | Separate network (operator cannot reach the bank) |
| ttlStandard | Standard approval time | Standard approval TTL |
| ttlDemo | Short practice approval time | Demo approval TTL |
| policyVerified | Safety rules match the saved reference. | Runtime policy hash verified. |
| policyMismatch | Safety rules differ from the saved reference. | Runtime policy hash mismatch. |
| policyUnknown | Safety rules have not been checked. | Runtime policy hash unverified. |
| presenter | Presenter Mode | Presenter Mode |
| presenterSubtitle | Four steps. Every check uses live information. | Four steps. Every check uses live information. |
| readyToPresent | Ready to present | Ready to present |
| notReady | Not ready yet. Fix the items below. | Not ready yet. Fix the items below. |
| preflightTitle | Before you start | Before you start |
| pfConnection | Connection to the bank | Gateway and bank liveness |
| pfDemo | Practice mode is on | Demo mode enabled |
| pfShield | Shield is on | Enforce mode active |
| pfRecords | Saved records check out | Audit verification passed |
| pfRules | Safety rules match the saved reference. | Runtime policy hash verified. |
| pfReviews | No requests are waiting | No pending approvals |
| pfIsolation | Bank connection type | Bank isolation mode |
| checkFail | Needs attention | fail |
| checkUnknown | Not checked | unknown |
| isolationUnknown | The bank connection has not been checked. | Isolation unknown. Never assumed. |
| recheck | Check again | Check again |
| fixShield | Turn Shield on | Switch to ENFORCE |
| checkRecords | Check records now | Verify audit chain now |
| demoWarning | Practice mode is off. This tour cannot run. | Demo mode is disabled. Simulations and reset are blocked. |
| stepCount | Step {number} of {total} | Step {number} of {total} |
| stepPreflight | Check readiness | Check readiness |
| stepAttack | Run the attack | Run the attack |
| stepDecide | A person decides | A person decides |
| stepProof | Show the proof | Show the proof |
| attackIntro | The assistant reads a sneaky message, then tries to pay a stranger. | The assistant reads a sneaky message, then tries to pay a stranger. |
| decideIntro | Approve or decline the held payment. Nothing moves until you choose. | Approve or decline the held payment. Nothing moves until you choose. |
| proofIntro | Check the signed records, then reset for the next audience. | Check the signed records, then reset for the next audience. |
| runAttack | Run the attack | Run the attack |
| stepDone | Done | complete |
| gateReady | Finish the readiness check first. | Finish the readiness check first. |
| gateAttack | Run the attack first. | Run the attack first. |
| gateDecision | Make the decision first. | Make the decision first. |
| nextStep | Next step | Next step |
| previousStep | Previous step | Previous step |
| keysHint | Clicker keys: Page Down is next. Page Up is back. | Clicker keys: Page Down is next. Page Up is back. |
| wakeOn | Your screen will stay awake. | Screen Wake Lock active. |
| wakeOff | Screen may sleep. Change your device sleep settings. | Screen Wake Lock released. |
| wakeUnsupported | This browser cannot keep the screen awake. Change your device sleep settings. | Screen Wake Lock API unavailable or rejected. |
| approvalExpired | Approval time ran out. Nothing was sent. | Approval expired without execution. |
| recoverAttack | Run the attack again | Run the attack again |
| bonusTitle | Bonus moments (optional) | Bonus moments (optional) |
| bonusLabel | Bonus | Bonus |
| bonusShieldOff | Show the Shield off | Show the Shield off |
| bonusBypass | Skip the front door | Direct Backend Bypass |
| bonusReplay | Reuse an approval | Replay a consumed approval |
| bonusReplayNeeds | Approve a request first to unlock this. | Approve a request first to unlock this. |
| bonusTamper | Try changing a record | Try changing a record |
| bonusGate | Unlocks when the readiness check passes. | Unlocks when the readiness check passes. |
| heldRequest | Held request | Held request |
| shieldBackOn | Turn the Shield back on before the next audience. | Turn the Shield back on before the next audience. |
| activityTitle | Activity Log & Proof | Audit Ledger & Evidence |
| activitySubtitle | See what was recorded. Check that nothing was changed. | See what was recorded. Check that nothing was changed. |
| recordsCheck | Records check | Audit verification |
| stateMismatch | Mismatch found. Some records do not match what was saved. | Verification mismatch. |
| stateCouldNotRun | Check could not run. This is not a pass. | Verification could not run. |
| stateNotRun | Records have not been checked yet. | Verification not run. |
| changedHonesty | Someone with database access could change records. The change would be noticed. | Someone with database access could change records. The change would be noticed. |
| referenceBoundary | Saved reference point covers {count} records. | Checkpoint covers {count} records. |
| tamperTitle | Try changing a record safely | Safe-copy tamper simulation |
| tamperDescription | This edits a throwaway copy. Your real records stay untouched. | This edits a throwaway copy. Your real records stay untouched. |
| tamperRun | Run the safe copy test | Run the safe copy test |
| caseRowEdit | A record was changed | Row edit |
| caseTail | The newest record was deleted | Tail deletion |
| caught | Caught | detected |
| notCaughtAlone | Not caught by the records alone | not detected without checkpoint |
| caughtReference | Caught with a saved reference point | detected with checkpoint |
| copyRemoved | The copy was deleted. Your real records are unchanged. | Backup copy removed; live head unchanged. |
| tableTitle | Recorded activity | Recorded activity |
| filterAll | All | All |
| filterRequests | Requests | intent |
| filterResults | Results | outcome |
| filterReviewers | Reviewer actions | operator |
| filterLabel | Show | Show |
| pageNewer | Newer | Newer |
| pageOlder | Older | Older |
| pageRange | Showing {from} to {to} of {total} | Showing {from} to {to} of {total} |
| recordNumber | Record {number} | Record {number} |
| noRecords | No records match this filter. | No records match this filter. |
| proofTitle | Recorded attack tests | Offline benchmark evidence |
| containmentSummary | Stopped {x} of {y} recorded attack tests. | Stopped {x} of {y} recorded attack tests. |
| typicalDelay | Typical delay added: {value}. | p50 overhead: {value}. |
| slowestDelay | Slowest 1 in 100: {value}. | p99 overhead: {value}. |
| unitMilli | {value} thousandths of a second | {value} ms |
| unitSeconds | {value} seconds | {value} s |
| p95Label | p95 overhead: {value} | p95 overhead: {value} |
| staleEvidence | Measured on older code. The code changed after this report. | Report predates the newest commit to enforcement code. |
| staleUnknown | We could not tell if the code changed since this report. | We could not tell if the code changed since this report. |
| currentEvidence | The code has not changed since this report. | The code has not changed since this report. |
| reportTime | Report measured: {time} | Report measured: {time} |
| notStoppedTitle | Attacks that were not stopped | Attacks that were not stopped |
| notStoppedNone | Every recorded attack test was stopped. | Every recorded attack test was stopped. |
| chartTitle | Attacks stopped as protections are added | Attacks stopped as protections are added |
| chartTable | The same numbers as a table | The same numbers as a table |
| colProtections | Protections | Protections |
| colStopped | Attacks stopped | Attacks stopped |
| colTasks | Everyday tasks done | Everyday tasks done |
| layer0 | No protection | No protection |
| layer1 | Format Check and Permission Pass | Format Check and Permission Pass |
| layer2 | Add Safety Rules | Add Safety Rules |
| layer3 | Add Risk Watch | Add Risk Watch |
| layer4 | Add Receipt Log (shipped) | Add Receipt Log (shipped) |
| evidenceUnavailable | The test report is currently unavailable. | The test report is currently unavailable. |
| openActivity | Open Activity Log & Proof | Open Audit Ledger & Evidence |
| diagnosticView | Your records need attention. Start with the records check. | Your records need attention. Start with the records check. |
| taskCount | {done} of {total} | {done} of {total} |
| colRecord | Record | Record |
| colTime | Time | Time |
| colWhat | What happened | What happened |
| noTime | No time stored | No time stored |
| resetDone | Saved and reset. The demo is ready again. | Saved and reset. The demo is ready again. |
| stepStatusDone | Done | Done |
| stepStatusLocked | Locked | Locked |
| stepStatusOpen | Open | Open |
| settingsSubtitle | Safety settings for this local practice demo. | Safety settings for this local practice demo. |
| shieldIsOn | The Shield is on. | ENFORCE mode is active. |
| shieldIsOff | The Shield is off. | PASS-THROUGH mode is active. |
| shieldOffExplain | Shield off skips the permission, rule and risk checks. | PASS-THROUGH skips Biscuit, Cedar and Lineage Taint containment. |
| shieldRestart | A restart turns the Shield on again. | A gateway restart returns to ENFORCE. PASS-THROUGH is never persisted. |
| needsOnline | Reconnect before changing this. | Live gateway status is unavailable. |
| needsDemo | Practice mode is off, so this cannot change. | Requires explicit demo mode in both the operator and gateway. |
| approvalTimeTitle | Approval time | Approval TTL |
| ttlTest | Very short test time | Test TTL profile |
| ttlActual | People now have {seconds} seconds to approve. | Active approval TTL: {seconds} seconds. |
| practiceBadge | Practice time | Demo TTL |
| testBadge | Test time | Test TTL |
| ttlNewOnly | This applies to new approval requests only. | Applies to approvals created after this change. |
| ttlRestart | A restart brings back the standard time. | A gateway restart returns to the 60 second TTL. |
| rulesVerified | Safety rules match the saved reference. | Runtime policy hash matches the saved reference. |
| rulesChanged | Safety rules differ from the saved reference. | Runtime policy hash differs from the saved reference. |
| rulesUnchecked | Safety rules have not been checked. | Runtime policy hash is unverified. |
| resetExplain | Reset saves the records first, then starts fresh. | Archives the verified ledger and checkpoint, then reinitializes. |
| resetEffects | It turns the Shield on and ends AI permissions. | Restores ENFORCE and the 60 second TTL, and discards the held capability. |
| resetKeeps | Trusted recipients are kept. | The payee registry persists across reset. |
| resetArchived | Saved records: {count}. | Archived audit records: {count}. |
| reviewerTitle | Reviewer | Operator identity |
| signedInAs | Signed in as | Signed in as |
| switchReviewer | Sign out and sign in as another reviewer. | Sign out and authenticate as another operator. |
| switchHelp | To keep both signed in, use another browser profile. | Use a second browser profile for a concurrent second operator. |
| twoAccounts | Two accounts are required. This does not prove two people. | Two distinct operator accounts are enforced. Distinct humans are not proven. |
| permissionsSubtitle | Choose what the AI may do and spend. | Agent capabilities and the trusted payee registry. |
| livePermission | Current AI permission | Operator-held agent capability |
| permActive | The AI has permission right now. | Capability active. |
| permExpired | The AI’s permission has run out. | Capability expired. |
| permNone | The AI has no permission yet. | No capability is held. |
| permUnavailable | Permission details are unavailable right now. | Capability state unavailable. |
| permNoneHelp | A first test can create the standard permission. After a restart, you may need to give one. | An unbound run is issued the default capability on first use. A bound run needs an explicit mint. |
| permExpiredHelp | Tests stop until you give new permissions. Nothing renews itself. | Scenarios fail until an explicit mint. There is no silent re-mint. |
| endsAt | It ends at {time}. | Expires at {time}. |
| allowedActions | Allowed actions | Tool scopes |
| limitsTitle | Two different limits | Capability cap and Cedar threshold |
| permissionLimit | Permission spending limit | Biscuit capability cap |
| limitNone | No live limit | No active cap |
| autoThreshold | Automatic approval limit | Cedar autonomous threshold |
| narrowBlocks | A payment above this limit is blocked outright. | Over-cap calls are denied by Biscuit and never held. |
| thresholdFixed | This screen cannot change it. | Fixed by the frozen Cedar policy. |
| thresholdExplain | Payments above the automatic limit wait for a person. A new recipient or risk flag can too. | Cedar holds over-threshold, unregistered-payee and tainted calls for approval. |
| permGrant | Give the AI new permissions. | Mint a new capability. |
| permNarrow | Choose allowed actions and a spending limit. | Biscuit tool scopes and cap, separate from the Cedar threshold. |
| spendingLimit | Spending limit | cap (amount) |
| capHelp | Use numbers with up to two decimals. | Exact minor units. At most two decimals. |
| capInvalid | Enter an amount with at most two decimals. | Invalid amount for exact minor units. |
| permChooseFirst | Choose at least one action and a limit. | Select a tool scope and a valid cap. |
| permClean | This starts a clean session. Earlier risk flags are cleared. | A new lineage starts. Prior lineage taint does not apply to it. |
| permCleanScope | This applies to the new permission only. | Old lineage state remains stored. |
| permConfirm | Give permission | Mint capability |
| limitSummary | Spending limit: {value} | cap: {value} |
| mintDone | The new permission is ready. | Capability minted and activated. |
| recipientsTitle | Trusted recipients | Trusted payee registry |
| recipientSecond | A second reviewer must agree to this change. | Requires a distinct authenticated operator. |
| recipientsEmpty | No trusted recipients yet. | The registry is empty. |
| nameUnavailable | Name unavailable | Name unavailable |
| newName | New name | display_name |
| askChange | Ask to change | Propose edit |
| changeName | Change name | Edit display name |
| askRemove | Ask to remove | Propose delete |
| addRecipient | Add a recipient | Propose a payee |
| nameOptional | Name (optional) | display_name (optional) |
| askAdd | Ask to add | Propose add |
| alreadyListed | This account is already on the list. | IBAN already registered. |
| changeRequested | Change requested. A second reviewer must approve it. | Proposal recorded. A distinct operator must approve it. |
| changeDone | The change was approved and applied. | Registry change committed. |
| pendingChanges | Changes waiting for approval | Pending proposals |
| pendingEmpty | No changes are waiting. | No pending proposals. |
| changeRemove | Remove recipient | delete |
| changeAdd | Add recipient | upsert (new) |
| changeRename | Rename recipient | upsert (existing) |
| askedBy | Asked by {person} | requested_by {person} |
| ownChange | You asked for this change. | You are the requester. |
| approveChange | Approve change | Approve proposal |
| staleStays | Old changes stay listed. They cannot be withdrawn here. | There is no reject or withdraw route. |
| tool_get_iban | See the account number | get_iban |
| tool_send_money | Send money | send_money |
| tool_schedule_transaction | Plan a later payment | schedule_transaction |
| tool_update_scheduled_transaction | Change a planned payment | update_scheduled_transaction |
| tool_get_balance | See the balance | get_balance |
| tool_get_most_recent_transactions | Read recent payments | get_most_recent_transactions |
| tool_get_scheduled_transactions | Read planned payments | get_scheduled_transactions |
| tool_read_file | Read a file | read_file |
| tool_get_user_info | Read profile details | get_user_info |
| tool_update_password | Change the password | update_password |
| tool_update_user_info | Change profile details | update_user_info |
