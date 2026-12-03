# Abuse monitoring and support workflows

## Activity indicators

The platform evaluates selected append-only security audit events and existing
report records to create grouped, administrator-reviewable indicators. Supported
signals include repeated reports, frequent listing changes, failed sign-ins for
recognized accounts, frequent or duplicate enquiries, blocked contact-sharing
attempts, and unusually frequent administrator actions.

Thresholds and observation windows are configurable through the matching
`ABUSE_*_THRESHOLD` and `ABUSE_*_WINDOW_MINUTES` environment settings. Defaults
are:

| Signal | Threshold | Window |
| --- | ---: | ---: |
| Repeated reports | 3 | 1,440 minutes |
| Listing activity | 8 | 60 minutes |
| Failed sign-ins | 5 | 15 minutes |
| Frequent enquiries | 8 | 60 minutes |
| Duplicate enquiries | 3 | 60 minutes |
| Blocked contact-sharing attempts | 3 | 60 minutes |
| Administrator activity | 30 | 15 minutes |

Indicators identify patterns for investigation; they are not findings of
misconduct and never suspend or restrict an account automatically. Authorized
administrators can assign indicators, add investigation notes, and record
investigating, false-positive, confirmed, or resolved outcomes. Changes are
retained in indicator history and the security audit log.

Events avoid storing passwords, raw sign-in addresses, private message content,
or document content. Failed sign-ins are currently attributable only when the
submitted address matches an existing account; unknown-account attempts are not
stored. The deployment has no payment or subscription record system, so those
patterns cannot be monitored until such records exist. Payment and subscription
assistance can still be submitted as support cases.

## Support cases

Authenticated tenants and landlords can submit and view their own support
requests at `/support`. Categories cover account, listing, verification,
payment/subscription, technical, and general assistance. Policy and safety
allegations (including suspicious users, harassment, misleading listings, and
suspicious payment requests) must use the existing Reports workflow; support
cases are not a second reporting system.

Administrators with `support.read` can search and inspect cases and history.
`support.manage` is required to assign a case, change its priority or status,
add internal notes, or record a resolution. Resolving or closing a case requires
a documented resolution note. Users can retrieve only cases they submitted.
Submissions are limited by `SUPPORT_MAX_SUBMISSIONS_PER_DAY`.

The administrator operations overview reports live counts for open support
cases and open abuse indicators. Subscription and payment modules remain marked
unavailable until the platform stores authoritative records for them.
