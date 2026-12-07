# Security incident response

## Reporting

Anyone who suspects a security incident reports it in the #security-alerts
channel and pages the security on-call through the paging tool. Do not discuss
suspected incidents in public channels.

## Severity levels

Severity 1 covers confirmed data exposure or an active intrusion; the response
must start within 15 minutes. Severity 2 covers vulnerabilities that are
exploitable but not yet exploited; the response starts within four hours.

## Credential leaks

A leaked API key or password is revoked immediately, then rotated, and the audit
log is reviewed for use of the credential during the exposure window.
